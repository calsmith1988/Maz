"""
Canonical metric computations per contracts/CONTRACT.md.

Definitions are explicit and immutable per version:
  acos = spend / sales
  cpc  = spend / clicks
  ctr  = clicks / impressions
  cvr  = orders / clicks

Returns None when the denominator is zero (prevents division errors
and signals "insufficient data" to downstream consumers).
"""


def compute_acos(spend: float, sales: float) -> float | None:
    if sales <= 0:
        return None
    return round((spend / sales) * 100.0, 2)


def compute_cpc(spend: float, clicks: int) -> float | None:
    if clicks <= 0:
        return None
    return round(spend / clicks, 4)


def compute_ctr(clicks: int, impressions: int) -> float | None:
    if impressions <= 0:
        return None
    return round((clicks / impressions) * 100.0, 4)


def compute_cvr(orders: int, clicks: int) -> float | None:
    if clicks <= 0:
        return None
    return round((orders / clicks) * 100.0, 4)


def attach_derived_metrics(row) -> None:
    """Compute and attach all derived metrics to a canonical row in-place."""
    row.acos = compute_acos(row.spend, row.sales)
    row.cpc = compute_cpc(row.spend, row.clicks)
    row.ctr = compute_ctr(row.clicks, row.impressions)
    row.cvr = compute_cvr(row.orders, row.clicks)
