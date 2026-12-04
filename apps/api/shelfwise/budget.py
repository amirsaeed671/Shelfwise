"""Hard daily spend cap. Over the cap, searches fall back to the hybrid baseline.

Spend is the sum of query_log.cost_usd since 00:00 UTC, so it survives restarts and is
shared by every API process using the same database. A call is only allowed if its
worst-case cost still fits under the cap, so the cap is never exceeded by a final call.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from shelfwise.db import connection

SPENT_TODAY_SQL = """
SELECT coalesce(sum(cost_usd), 0) AS spent
FROM query_log
WHERE created_at >= date_trunc('day', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC'
"""


@dataclass(frozen=True)
class BudgetCheck:
    allowed: bool
    spent_usd: Decimal
    cap_usd: Decimal
    needed_usd: Decimal


def spent_today_usd() -> Decimal:
    with connection() as conn:
        row = conn.execute(SPENT_TODAY_SQL).fetchone()
    return Decimal(row["spent"]) if row else Decimal(0)


def check(cap_usd: float, needed_usd: Decimal, spent_usd: Decimal | None = None) -> BudgetCheck:
    cap = Decimal(str(cap_usd))
    spent = spent_today_usd() if spent_usd is None else spent_usd
    return BudgetCheck(
        allowed=cap > 0 and spent + needed_usd <= cap,
        spent_usd=spent,
        cap_usd=cap,
        needed_usd=needed_usd,
    )
