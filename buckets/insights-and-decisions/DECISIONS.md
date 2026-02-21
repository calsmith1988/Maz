# Decisions

## D-401: Deterministic-first recommendation logic

Use deterministic logic for core recommendation paths before adding probabilistic methods.

## D-402: Significance gating

Require minimum volume/quality thresholds to avoid overreacting to noisy data.

## D-403: Explainable recommendations

Every recommendation must include clear metric evidence and reason codes.

## D-404: DecisionOutput as canonical return type

`DecisionEngine.evaluate()` returns `DecisionOutput` (not bare `list[Recommendation]`).
This includes `recommendations[]`, `change_candidates[]`, `risk_flags[]`, and `summary` — matching the contract.
`change_candidates` is the actionable subset of recommendations.
`risk_flags` surface data-quality and significance warnings.
`summary` is a human-readable narrative safe for LLM/UI consumption.

## D-405: Coverage gating from read model

The pipeline passes `coverage_pct` from the read model into the decision engine.
If coverage is below 50%, the engine produces a hold with a high-severity risk flag.
This prevents acting on incomplete data.

## D-406: Native insight services replace legacy agents

All 6 legacy agents ported to native services accepting canonical data types:
- `DecisionEngine` — budget monitoring (D-401 through D-405)
- `CampaignAnalysisService` — campaign health categorization (winning/healthy/struggling/stale/wasteful)
- `BidOptimizationService` — keyword-level bid adjustments using `suggested_bid = cpc * (target_acos / actual_acos)`, clamped to ±30% per cycle
- `KeywordOpportunityService` — match type promotion, negative keyword suggestions, duplicate detection
- `AccountAuditService` — budget utilization, ACoS efficiency breakdown, composite health score, risk flags

## D-407: Canonical data as service input

Insight services accept `CanonicalCampaignRow` and `CanonicalKeywordRow` lists as input parameters.
The app layer queries the canonical store and passes data in. This avoids cross-service imports and keeps the insights bucket dependency-clean.

## D-408: No execution logic in insights

The insights bucket recommends actions as structured objects (Recommendation dataclass).
It never executes them. Execution belongs in `services/policy_and_execution`.
Change candidates represent the actionable subset; non-actionable items (hold, monitor) are excluded.

## D-409: Composite health scoring

`AccountAuditService` produces a 0-100 health score from:
ACoS component (±20), efficiency component (±15), waste component (±10), budget utilization (±5), and stale campaign penalty. Scoring is deterministic and documented so users understand the grade.

## D-410: Bid clamping for safety

`BidOptimizationService` limits bid changes to ±30% per evaluation cycle, with absolute floor ($0.02) and ceiling ($100). This prevents runaway bid escalation from noisy data.
