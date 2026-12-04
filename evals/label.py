"""Merge evals/grades.txt into the `labels` of evals/queries.jsonl.

    uv run --project apps/api python evals/label.py

grades.txt has one line per query:  `q001 d=<default> <idx>:<grade> ...`
`idx` is a position in that query's pool in evals/pools.json; every pooled product not listed
gets the default grade. A `q001+ <idx>:<grade> ...` line adds grades for products appended later
by `pool.py --extend`. Grades are 0-3:

    3  exactly what was asked (meets every stated constraint)
    2  a good answer (right product type, a constraint unknown or slightly off)
    1  related (same area, but the wrong type or it breaks a constraint)
    0  irrelevant, or it contains something the query explicitly excludes

Products outside the pool are unjudged. evals/run.py reports how many of the top 10 are
unjudged so a retrieval change that surfaces new products is visible, not silently scored 0.
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def parse_grades(text: str) -> dict[str, tuple[int, dict[int, int]]]:
    out: dict[str, tuple[int, dict[int, int]]] = {}
    for raw in text.splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        qid, *rest = line.split()
        if qid.endswith("+"):  # continuation: grades for products appended by pool.py --extend
            base = qid[:-1]
            if base not in out:
                raise ValueError(f"{qid} before {base}")
            for pair in rest:
                idx, grade = pair.split(":")
                out[base][1][int(idx)] = int(grade)
            continue
        default, *pairs = rest
        if not default.startswith("d="):
            raise ValueError(f"{qid}: expected d=<grade>, got {default!r}")
        grades: dict[int, int] = {}
        for pair in pairs:
            idx, grade = pair.split(":")
            grades[int(idx)] = int(grade)
        if qid in out:
            raise ValueError(f"{qid} graded twice")
        out[qid] = (int(default[2:]), grades)
    return out


def main() -> None:
    pools: dict[str, list[str]] = json.loads((ROOT / "pools.json").read_text())
    grades = parse_grades((ROOT / "grades.txt").read_text())
    path = ROOT / "queries.jsonl"
    queries = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    for q in queries:
        pool = pools[q["id"]]
        default, explicit = grades[q["id"]]
        bad = [i for i in explicit if i >= len(pool)]
        if bad:
            raise ValueError(f"{q['id']}: indexes {bad} are outside the pool ({len(pool)})")
        labels = {pid: explicit.get(i, default) for i, pid in enumerate(pool)}
        for g in labels.values():
            if g not in (0, 1, 2, 3):
                raise ValueError(f"{q['id']}: grade {g} is not 0-3")
        q["labels"] = labels
    path.write_text("".join(json.dumps(q) + "\n" for q in queries))
    rel = [sum(1 for g in q["labels"].values() if g >= 2) for q in queries]
    print(f"labelled {len(queries)} queries, {sum(len(q['labels']) for q in queries)} judgements")
    print(
        f"relevant (>=2) per query: min {min(rel)}, mean {sum(rel) / len(rel):.1f}, max {max(rel)}"
    )


if __name__ == "__main__":
    main()
