"""Shelfwise ingest: Open Food Facts export -> filtered snapshot -> Postgres (+ embeddings).

Two steps, so the slow download/filter only has to happen once:

    # 1. Stream the full OFF CSV export (~1.5 GB gzipped), keep English supplements,
    #    snacks and drinks, write a small snapshot (committed to the repo).
    uv run --project apps/api python data/ingest.py extract \
        --source https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz

    # 2. Load the snapshot into Postgres, build the BM25 term index, embed every product.
    uv run --project apps/api python data/ingest.py load

Open Food Facts data is (c) Open Food Facts contributors, under the Open Database
Licence (ODbL). The snapshot in data/snapshot/ is a derived database under the same licence.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import io
import json
import re
import sys
import time
import urllib.request
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
DEFAULT_SNAPSHOT = ROOT / "snapshot" / "products.jsonl.gz"
DEFAULT_REPORT = ROOT / "snapshot" / "REPORT.md"
DEFAULT_VECTORS = ROOT / "snapshot" / "embeddings.bge-small-en-v1.5.npz"
OFF_CSV_URL = "https://static.openfoodfacts.org/data/en.openfoodfacts.org.products.csv.gz"

ENGLISH_COUNTRIES = {
    "en:united-kingdom",
    "en:united-states",
    "en:ireland",
    "en:canada",
    "en:australia",
    "en:new-zealand",
}

# Shelf -> OFF category tags that put a product on that shelf. First match wins,
# so the order matters: a protein bar is a supplement-ish snack, we call it a snack.
SHELVES: dict[str, set[str]] = {
    "supplements": {
        "en:dietary-supplements",
        "en:food-supplements",
        "en:vitamins",
        "en:multivitamins",
        "en:protein-powders",
        "en:bodybuilding-supplements",
        "en:minerals",
        "en:probiotics",
        "en:fish-oils",
        "en:collagen",
    },
    "snacks": {
        "en:snacks",
        "en:sweet-snacks",
        "en:salty-snacks",
        "en:bars",
        "en:protein-bars",
        "en:cereal-bars",
        "en:nuts",
        "en:dried-fruits",
        "en:crackers",
        "en:chips-and-fries",
        "en:popcorn",
        "en:biscuits",
        "en:chocolates",
    },
    "drinks": {
        "en:beverages",
        "en:teas",
        "en:herbal-teas",
        "en:coffees",
        "en:plant-based-milks",
        "en:energy-drinks",
        "en:waters",
        "en:juices",
        "en:sodas",
        "en:kombuchas",
    },
}
SHELF_ORDER = ["supplements", "snacks", "drinks"]

# Per-100g nutrition fields we keep (OFF column -> our key).
NUTRITION = {
    "energy-kcal_100g": "kcal",
    "fat_100g": "fat_g",
    "saturated-fat_100g": "saturated_fat_g",
    "carbohydrates_100g": "carbs_g",
    "sugars_100g": "sugars_g",
    "added-sugars_100g": "added_sugars_g",
    "fiber_100g": "fiber_g",
    "proteins_100g": "protein_g",
    "salt_100g": "salt_g",
    "caffeine_100g": "caffeine_g",
}

MAX_INGREDIENTS = 600
MAX_NAME = 160
ASCII_RATIO = 0.95  # crude "is this English text" check for names and ingredients


def _ascii_ratio(text: str) -> float:
    if not text:
        return 0.0
    return sum(1 for c in text if ord(c) < 128) / len(text)


def _tags(raw: str) -> list[str]:
    return [t.strip() for t in raw.split(",") if t.strip()]


def _clean_list(raw: str, limit: int) -> list[str]:
    """OFF '*_en' columns: comma-separated English names; drop untranslated 'xx:foo' tags."""
    out: list[str] = []
    for item in _tags(raw):
        if re.match(r"^[a-z]{2}:", item):
            continue
        item = item.strip()
        if item and item.lower() not in {i.lower() for i in out}:
            out.append(item)
        if len(out) >= limit:
            break
    return out


def _float(raw: str) -> float | None:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if value != value or value < 0 or value > 5000:  # NaN or obviously broken
        return None
    return round(value, 2)


def _open_source(source: str) -> io.TextIOBase:
    if source.startswith("http://") or source.startswith("https://"):
        req = urllib.request.Request(source, headers={"User-Agent": "Shelfwise-ingest/0.1"})
        raw = urllib.request.urlopen(req, timeout=60)  # noqa: S310 - fixed public URL
        return io.TextIOWrapper(gzip.GzipFile(fileobj=raw), encoding="utf-8", errors="replace")
    return io.TextIOWrapper(gzip.open(source, "rb"), encoding="utf-8", errors="replace")


def iter_rows(source: str) -> Iterator[dict[str, str]]:
    csv.field_size_limit(sys.maxsize)
    with _open_source(source) as fh:
        reader = csv.DictReader(fh, delimiter="\t", quoting=csv.QUOTE_NONE)
        yield from reader


def normalise(row: dict[str, str], drops: Counter[str]) -> dict[str, Any] | None:
    """Return a cleaned product, or None (and count why) if it should be dropped."""
    code = (row.get("code") or "").strip()
    if not code.isdigit() or not (8 <= len(code) <= 14):
        drops["bad_code"] += 1
        return None

    countries = set(_tags(row.get("countries_tags", "")))
    if not countries & ENGLISH_COUNTRIES:
        drops["not_english_market"] += 1
        return None

    cats = set(_tags(row.get("categories_tags", "")))
    shelf = next((s for s in SHELF_ORDER if cats & SHELVES[s]), None)
    if shelf is None:
        drops["off_shelf_category"] += 1
        return None

    name = re.sub(r"\s+", " ", row.get("product_name", "")).strip()
    if len(name) < 3 or _ascii_ratio(name) < ASCII_RATIO:
        drops["no_english_name"] += 1
        return None

    ingredients = re.sub(r"\s+", " ", row.get("ingredients_text", "")).strip()
    if len(ingredients) < 10 or _ascii_ratio(ingredients) < ASCII_RATIO:
        drops["no_english_ingredients"] += 1
        return None

    categories = _clean_list(row.get("categories_en", ""), 10)
    if not categories:
        drops["no_english_categories"] += 1
        return None

    nutrition = {
        key: v for col, key in NUTRITION.items() if (v := _float(row.get(col, ""))) is not None
    }
    nova = row.get("nova_group", "").strip()
    nutriscore = row.get("nutriscore_grade", "").strip().lower()
    brand = _clean_list(row.get("brands", ""), 1)

    return {
        "id": code,
        "name": name[:MAX_NAME],
        "brand": brand[0][:80] if brand else None,
        "shelf": shelf,
        "categories": categories,
        "labels": _clean_list(row.get("labels_en", ""), 12),
        "allergens": [a.removeprefix("en:") for a in _tags(row.get("allergens_en", ""))][:10],
        "ingredients": ingredients[:MAX_INGREDIENTS],
        "quantity": (row.get("quantity") or "").strip()[:40] or None,
        "nutrition": nutrition,
        "nutriscore": nutriscore if nutriscore in {"a", "b", "c", "d", "e"} else None,
        "nova": int(nova) if nova in {"1", "2", "3", "4"} else None,
        "image_url": (row.get("image_small_url") or "").strip() or None,
        "popularity": int(row.get("unique_scans_n") or 0)
        if (row.get("unique_scans_n") or "").isdigit()
        else 0,
    }


def extract(source: str, out: Path, report: Path, shelf_caps: dict[str, int]) -> None:
    drops: Counter[str] = Counter()
    seen_names: dict[tuple[str, str], dict[str, Any]] = {}
    total = 0
    started = time.monotonic()
    for row in iter_rows(source):
        total += 1
        if total % 500_000 == 0:
            print(f"  scanned {total:,} rows, kept {len(seen_names):,}", file=sys.stderr)
        product = normalise(row, drops)
        if product is None:
            continue
        key = (product["name"].lower(), (product["brand"] or "").lower())
        existing = seen_names.get(key)
        if existing is not None:
            drops["duplicate_name_brand"] += 1
            # Keep the more-scanned (usually better-maintained) record.
            if product["popularity"] > existing["popularity"]:
                seen_names[key] = product
            continue
        seen_names[key] = product

    # Per-shelf caps, most-scanned first: scans are a decent proxy for a well-maintained
    # record, and the caps stop snacks (~70% of matches) from crowding out supplements.
    products = []
    for shelf in SHELF_ORDER:
        on_shelf = sorted(
            (p for p in seen_names.values() if p["shelf"] == shelf),
            key=lambda p: (-p["popularity"], p["id"]),
        )
        cap = shelf_caps[shelf]
        if len(on_shelf) > cap:
            drops[f"over_{shelf}_cap_least_scanned"] += len(on_shelf) - cap
        products.extend(on_shelf[:cap])
    products.sort(key=lambda p: p["id"])

    out.parent.mkdir(parents=True, exist_ok=True)
    with gzip.open(out, "wt", encoding="utf-8") as fh:
        for p in products:
            fh.write(json.dumps(p, ensure_ascii=False, sort_keys=True) + "\n")

    shelves = Counter(p["shelf"] for p in products)
    lines = [
        "# Snapshot report",
        "",
        f"Source: `{source if source.startswith('http') else Path(source).name}`",
        f"Rows scanned: {total:,}",
        f"Shelf caps: {shelf_caps}",
        f"Products kept: {len(products):,}",
        f"Time: {time.monotonic() - started:.0f} s",
        "",
        "## Kept, by shelf",
        "",
        *[f"- {s}: {shelves[s]:,}" for s in SHELF_ORDER],
        "",
        "## Dropped, by first failing rule",
        "",
        "Rules run in this order; each row is counted once, under the first rule it fails.",
        "",
        *[f"- `{reason}`: {count:,}" for reason, count in drops.most_common()],
        "",
        "Open Food Facts data © Open Food Facts contributors, ODbL "
        "(https://opendatacommons.org/licenses/odbl/1-0/).",
        "",
    ]
    report.write_text("\n".join(lines))
    print("\n".join(lines))


def iter_snapshot(path: Path) -> Iterator[dict[str, Any]]:
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                yield json.loads(line)


def load(snapshot: Path, limit: int | None, skip_embeddings: bool, vectors: Path | None) -> None:
    sys.path.insert(0, str(ROOT.parent / "apps" / "api"))
    from shelfwise.loader import load_products  # noqa: PLC0415 - path set above

    products = list(iter_snapshot(snapshot))
    if limit:
        products = products[:limit]
    load_products(products, embed=not skip_embeddings, precomputed=vectors)


def already_loaded() -> bool:
    sys.path.insert(0, str(ROOT.parent / "apps" / "api"))
    from shelfwise.db import connection  # noqa: PLC0415 - path set above

    with connection() as conn:
        row = conn.execute("SELECT count(*) AS n FROM product_embeddings").fetchone()
    n = int(row["n"]) if row else 0
    if n:
        print(
            f"already loaded: {n:,} products with embeddings; skipping (drop --if-empty to reload)"
        )
    return n > 0


def export_vectors(snapshot: Path, out: Path) -> None:
    sys.path.insert(0, str(ROOT.parent / "apps" / "api"))
    from shelfwise.loader import export_embeddings  # noqa: PLC0415 - path set above

    n = export_embeddings(list(iter_snapshot(snapshot)), out)
    print(f"wrote {n:,} vectors to {out}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    ex = sub.add_parser("extract", help="filter the OFF export into a snapshot")
    ex.add_argument("--source", default=OFF_CSV_URL, help="URL or local path of the .csv.gz export")
    ex.add_argument("--out", type=Path, default=DEFAULT_SNAPSHOT)
    ex.add_argument("--report", type=Path, default=DEFAULT_REPORT)
    ex.add_argument("--max-supplements", type=int, default=8_000)
    ex.add_argument("--max-snacks", type=int, default=11_000)
    ex.add_argument("--max-drinks", type=int, default=6_000)

    ld = sub.add_parser("load", help="load a snapshot into Postgres and embed it")
    ld.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    ld.add_argument("--limit", type=int, default=None, help="load only the first N products")
    ld.add_argument("--skip-embeddings", action="store_true")
    ld.add_argument(
        "--vectors",
        type=Path,
        default=DEFAULT_VECTORS,
        help="precomputed embeddings to load first (products whose text changed are re-embedded)",
    )
    ld.add_argument("--no-vectors", action="store_true", help="embed everything locally")
    ld.add_argument(
        "--if-empty", action="store_true", help="do nothing if products are already loaded"
    )

    xv = sub.add_parser("export-vectors", help="write stored embeddings next to the snapshot")
    xv.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    xv.add_argument("--out", type=Path, default=DEFAULT_VECTORS)

    args = parser.parse_args()
    if args.cmd == "extract":
        caps = {
            "supplements": args.max_supplements,
            "snacks": args.max_snacks,
            "drinks": args.max_drinks,
        }
        extract(args.source, args.out, args.report, caps)
    elif args.cmd == "export-vectors":
        export_vectors(args.snapshot, args.out)
    else:
        vectors = None if args.no_vectors else args.vectors
        if args.if_empty and already_loaded():
            return
        load(args.snapshot, args.limit, args.skip_embeddings, vectors)


if __name__ == "__main__":
    main()
