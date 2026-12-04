"""Build labelling pools: the union of the BM25 top-N and vector top-N for each query.

    uv run --project apps/api python evals/pool.py --depth 20 > /tmp/pools.txt

Prints each query's pool in a compact form for a human to grade 0-3, and writes the pool
(the exact judged set, in print order) to evals/pools.json. evals/label.py then merges the
grades into queries.jsonl. Products in the pool that get no grade count as judged 0.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "apps" / "api"))

from shelfwise import retrieve  # noqa: E402


def summary(p: dict[str, object]) -> str:
    n = p["nutrition"] or {}
    assert isinstance(n, dict)
    nut = " ".join(
        f"{k.removesuffix('_g')}={n[k]:g}"
        for k in ("kcal", "sugars_g", "added_sugars_g", "protein_g", "salt_g", "caffeine_g")
        if k in n
    )
    cats = ", ".join(list(p["categories"] or [])[-3:])  # type: ignore[call-overload]
    labels = ", ".join(list(p["labels"] or [])[:5])  # type: ignore[call-overload]
    ingredients = str(p["ingredients"] or "")[:110]
    return (
        f"{p['name']} | {p['brand'] or '-'} | {p['shelf']} | cats: {cats} | labels: {labels} "
        f"| {nut} | ingr: {ingredients}"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--depth", type=int, default=20)
    parser.add_argument("--queries", type=Path, default=ROOT / "queries.jsonl")
    parser.add_argument("--out", type=Path, default=ROOT / "pools.json")
    parser.add_argument("--only", nargs="*", help="query IDs to pool (default: all)")
    parser.add_argument(
        "--extend",
        action="store_true",
        help="keep existing pools and append any bm25, vector or hybrid top-N product not yet in "
        "them; "
        "prints only the new products (grade them on a `qid+` line in grades.txt)",
    )
    args = parser.parse_args()

    queries = [json.loads(line) for line in args.queries.read_text().splitlines() if line.strip()]
    pools: dict[str, list[str]] = json.loads(args.out.read_text()) if args.out.exists() else {}
    for q in queries:
        if args.only and q["id"] not in args.only:
            continue
        if args.extend and q["id"] in pools:
            old = pools[q["id"]]
            fused = retrieve.hybrid(q["query"], 50, args.depth).ids
            others = (
                retrieve.bm25(q["query"], args.depth).ids
                + retrieve.vector(q["query"], args.depth).ids
            )
            new = list(dict.fromkeys(pid for pid in fused + others if pid not in old))
            if new:
                pools[q["id"]] = old + new
                products = retrieve.fetch_products(new)
                print(f"\n## {q['id']} [{q['type']}] {q['query']}")
                for i, pid in enumerate(new, start=len(old)):
                    print(f"{i:2d} {summary(products[pid])}")
            continue
        lexical = retrieve.bm25(q["query"], args.depth).ids
        semantic = retrieve.vector(q["query"], args.depth).ids
        pool: list[str] = []
        for pid in (
            [x for pair in zip(lexical, semantic, strict=False) for x in pair] + lexical + semantic
        ):
            if pid not in pool:
                pool.append(pid)
        pools[q["id"]] = pool
        products = retrieve.fetch_products(pool)
        print(f"\n## {q['id']} [{q['type']}] {q['query']}")
        for i, pid in enumerate(pool):
            print(f"{i:2d} {summary(products[pid])}")
    args.out.write_text(json.dumps(pools, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    main()
