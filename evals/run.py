"""Run the labelled eval set against one retrieval mode and report quality, latency and cost.

    uv run --project apps/api python evals/run.py --mode hybrid
    uv run --project apps/api python evals/run.py --mode all --check      # the CI gate
    uv run --project apps/api python evals/run.py --mode rerank --save    # needs ANTHROPIC_API_KEY

Metrics (graded labels 0-3 from evals/queries.jsonl; a product with no label counts as 0):
- nDCG@10 with gain 2^rel - 1; the ideal ranking is built from every judged product.
- MRR: 1 / rank of the first result with rel >= 2 (0 if none in the results).
- recall@20: share of the rel >= 2 products that appear in the top 20.
- unjudged@10: share of top-10 results that have no label. If this grows, re-pool and grade
  (evals/pool.py) before trusting a drop or a gain.

--check compares nDCG@10 per mode with evals/baseline.json and exits 1 if any mode is more
than --tolerance (default 0.02) below its baseline. --update-baseline writes the new numbers.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import os
import statistics
import subprocess
import sys
import time
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "apps" / "api"))

from shelfwise import embeddings  # noqa: E402
from shelfwise.config import get_settings  # noqa: E402
from shelfwise.main import build_service  # noqa: E402
from shelfwise.search import Mode, SearchService  # noqa: E402

MODES: tuple[Mode, ...] = ("bm25", "vector", "hybrid", "rerank")
CI_MODES: tuple[Mode, ...] = ("bm25", "vector", "hybrid")


def dcg(gains: list[int]) -> float:
    return sum((2**g - 1) / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg_at(ranked: list[str], labels: dict[str, int], k: int = 10) -> float:
    ideal = dcg(sorted(labels.values(), reverse=True)[:k])
    if ideal == 0:
        return 0.0
    return dcg([labels.get(pid, 0) for pid in ranked[:k]]) / ideal


def mrr(ranked: list[str], labels: dict[str, int], threshold: int = 2) -> float:
    for i, pid in enumerate(ranked, start=1):
        if labels.get(pid, 0) >= threshold:
            return 1.0 / i
    return 0.0


def recall_at(ranked: list[str], labels: dict[str, int], k: int = 20, threshold: int = 2) -> float:
    relevant = {pid for pid, g in labels.items() if g >= threshold}
    if not relevant:
        return 0.0
    return len(relevant & set(ranked[:k])) / len(relevant)


def unjudged_at(ranked: list[str], labels: dict[str, int], k: int = 10) -> float:
    top = ranked[:k]
    return sum(1 for pid in top if pid not in labels) / len(top) if top else 0.0


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = max(0, math.ceil(p / 100 * len(ordered)) - 1)
    return ordered[idx]


def git_sha() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        )
        dirty = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True)
        return out.stdout.strip() + ("-dirty" if dirty.stdout.strip() else "")
    except (OSError, subprocess.CalledProcessError):
        return os.environ.get("GITHUB_SHA", "unknown")[:7]


def load_queries(path: Path) -> list[dict[str, Any]]:
    queries = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    missing = [q["id"] for q in queries if not q["labels"]]
    if missing:
        raise SystemExit(f"queries without labels: {missing} (run evals/label.py)")
    return queries


async def run_mode(
    service: SearchService, mode: Mode, queries: list[dict[str, Any]]
) -> dict[str, Any]:
    per_query: list[dict[str, Any]] = []
    for q in queries:
        outcome = await service.search(q["query"], mode, source="eval")
        ids = outcome.ids
        labels: dict[str, int] = q["labels"]
        per_query.append(
            {
                "id": q["id"],
                "type": q["type"],
                "query": q["query"],
                "path": outcome.path,
                "ndcg@10": round(ndcg_at(ids, labels), 4),
                "mrr": round(mrr(ids, labels), 4),
                "recall@20": round(recall_at(ids, labels), 4),
                "unjudged@10": round(unjudged_at(ids, labels), 4),
                "latency_ms": round(outcome.latency_ms, 1),
                "rerank_ms": round(outcome.rerank_ms, 1) if outcome.rerank_ms is not None else None,
                "input_tokens": outcome.input_tokens,
                "output_tokens": outcome.output_tokens,
                "cost_usd": float(outcome.cost_usd),
                "dropped_ids": outcome.dropped_ids,
                "error": outcome.error,
                "top10": ids[:10],
            }
        )
    return {"summary": summarise(per_query), "queries": per_query}


def _mean(rows: list[dict[str, Any]], key: str) -> float:
    return round(statistics.fmean(r[key] for r in rows), 4) if rows else 0.0


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    latencies = [r["latency_ms"] for r in rows]
    cost = sum(Decimal(str(r["cost_usd"])) for r in rows)
    paths: dict[str, int] = {}
    for r in rows:
        paths[r["path"]] = paths.get(r["path"], 0) + 1
    by_type = {}
    for t in sorted({r["type"] for r in rows}):
        subset = [r for r in rows if r["type"] == t]
        by_type[t] = {
            "n": len(subset),
            "ndcg@10": _mean(subset, "ndcg@10"),
            "mrr": _mean(subset, "mrr"),
            "recall@20": _mean(subset, "recall@20"),
        }
    return {
        "n": len(rows),
        "ndcg@10": _mean(rows, "ndcg@10"),
        "mrr": _mean(rows, "mrr"),
        "recall@20": _mean(rows, "recall@20"),
        "unjudged@10": _mean(rows, "unjudged@10"),
        "p50_ms": round(percentile(latencies, 50), 1),
        "p95_ms": round(percentile(latencies, 95), 1),
        "cost_usd": float(cost),
        "cost_per_1k_usd": float(cost / len(rows) * 1000) if rows else 0.0,
        "input_tokens": sum(r["input_tokens"] for r in rows),
        "output_tokens": sum(r["output_tokens"] for r in rows),
        "dropped_ids": sum(r["dropped_ids"] for r in rows),
        "paths": paths,
        "by_type": by_type,
    }


def print_table(results: dict[str, dict[str, Any]]) -> None:
    head = (
        f"{'mode':8} {'nDCG@10':>8} {'MRR':>6} {'R@20':>6} {'unjdg':>6} "
        f"{'p50ms':>7} {'p95ms':>7} {'$/1k':>7}  paths"
    )
    print(head)
    print("-" * len(head))
    for mode, res in results.items():
        s = res["summary"]
        print(
            f"{mode:8} {s['ndcg@10']:8.4f} {s['mrr']:6.3f} {s['recall@20']:6.3f} "
            f"{s['unjudged@10']:6.3f} {s['p50_ms']:7.0f} {s['p95_ms']:7.0f} "
            f"{s['cost_per_1k_usd']:7.3f}  {s['paths']}"
        )
    print()
    types = sorted({t for r in results.values() for t in r["summary"]["by_type"]})
    print(f"{'nDCG@10 by type':16}" + "".join(f"{t:>12}" for t in types))
    for mode, res in results.items():
        bt = res["summary"]["by_type"]
        print(f"{mode:16}" + "".join(f"{bt[t]['ndcg@10']:12.4f}" for t in types))


def check(
    results: dict[str, dict[str, Any]], baseline: dict[str, Any], tolerance: float
) -> list[str]:
    failures = []
    for mode, res in results.items():
        base = baseline.get("modes", {}).get(mode)
        if base is None:
            print(f"check: no baseline for {mode}, skipped")
            continue
        now, then = res["summary"]["ndcg@10"], base["ndcg@10"]
        delta = now - then
        status = "FAIL" if delta < -tolerance else "ok"
        print(f"check {mode:7} nDCG@10 {then:.4f} -> {now:.4f} ({delta:+.4f})  {status}")
        if status == "FAIL":
            failures.append(f"{mode}: nDCG@10 fell {-delta:.4f} (> {tolerance})")
    return failures


async def main_async(args: argparse.Namespace) -> int:
    settings = get_settings()
    if args.provider:
        settings = settings.model_copy(update={"rerank_provider": args.provider})
    service = build_service(settings, log_queries=args.log)
    queries = load_queries(args.queries)
    if args.only:
        queries = [q for q in queries if q["id"] in args.only]
    modes: tuple[Mode, ...] = (
        CI_MODES if args.mode == "ci" else MODES if args.mode == "all" else (args.mode,)
    )
    if "rerank" in modes and service.reranker is None and args.mode == "all":
        print("rerank: no reranker configured (ANTHROPIC_API_KEY unset?), skipping rerank")
        modes = tuple(m for m in modes if m != "rerank")

    embeddings.warm_up()
    results: dict[str, dict[str, Any]] = {}
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    for mode in modes:
        started = time.perf_counter()
        res = await run_mode(service, mode, queries)
        res["config"] = {
            "mode": mode,
            "run_at": stamp,
            "git_sha": git_sha(),
            "queries": len(queries),
            "embedding_model": embeddings.MODEL_ID,
            "retrieve_depth": settings.retrieve_depth,
            "candidates": settings.candidates,
            "rrf_k": settings.rrf_k,
            "prompt_version": service.prompt.version if mode == "rerank" else None,
            "model_id": (service.reranker.model_id if service.reranker else None)
            if mode == "rerank"
            else None,
            "rerank_provider": settings.rerank_provider if mode == "rerank" else None,
            "wall_s": round(time.perf_counter() - started, 1),
        }
        results[mode] = res
        if args.save:
            out = ROOT / "results" / f"{stamp}-{mode}.json"
            out.parent.mkdir(exist_ok=True)
            out.write_text(json.dumps(res, indent=1) + "\n")
            print(f"wrote {out.relative_to(ROOT.parent)}")

    print_table(results)

    baseline_path = ROOT / "baseline.json"
    if args.update_baseline:
        baseline = json.loads(baseline_path.read_text()) if baseline_path.exists() else {}
        baseline.setdefault("modes", {})
        for mode, res in results.items():
            s = res["summary"]
            baseline["modes"][mode] = {
                k: s[k] for k in ("ndcg@10", "mrr", "recall@20", "unjudged@10")
            } | {
                "git_sha": res["config"]["git_sha"],
                "run_at": stamp,
                "model_id": res["config"]["model_id"],
                "prompt_version": res["config"]["prompt_version"],
            }
        baseline["tolerance"] = args.tolerance
        baseline_path.write_text(json.dumps(baseline, indent=1, sort_keys=True) + "\n")
        print(f"updated {baseline_path.relative_to(ROOT.parent)}")

    if args.check:
        failures = check(results, json.loads(baseline_path.read_text()), args.tolerance)
        if failures:
            print("EVAL GATE FAILED: " + "; ".join(failures))
            return 1
        print("eval gate passed")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "--mode",
        default="ci",
        choices=[*MODES, "all", "ci"],
        help="ci = bm25+vector+hybrid (no API key needed)",
    )
    parser.add_argument("--queries", type=Path, default=ROOT / "queries.jsonl")
    parser.add_argument("--only", nargs="*", help="query IDs to run")
    parser.add_argument("--provider", help="override SHELFWISE_RERANK_PROVIDER (e.g. fake)")
    parser.add_argument("--save", action="store_true", help="write evals/results/<ts>-<mode>.json")
    parser.add_argument("--check", action="store_true", help="fail if nDCG@10 drops vs baseline")
    parser.add_argument("--tolerance", type=float, default=0.02)
    parser.add_argument("--update-baseline", action="store_true")
    parser.add_argument(
        "--log", action="store_true", help="also write query_log rows (source=eval)"
    )
    sys.exit(asyncio.run(main_async(parser.parse_args())))


if __name__ == "__main__":
    main()
