# Decisions

## D-301: Keep summary-first response pattern

Current project added summary views to prevent LLM overload and improve reliability. Retain this as a core architectural rule.

## D-302: Separate read models from decision features

Read models are for fast understanding and UX; decision features are for recommendation logic.

## D-303: Protocol-based canonical data injection

`ReadModelQueryService` and `ReportGeneratorService` accept an optional `CampaignAggregator` protocol (satisfied by `CanonicalStore`). Without it, services return config-only data with appropriate uncertainty flags. With it, real metrics are included. This keeps `services/read_models` boundary-clean — no direct import of `services/canonical_model`.

## D-304: Graduated data availability signals

When canonical data is absent: `coverage_pct=0`, `uncertainty=high`, `available=False`. When present: `coverage_pct=100`, `uncertainty=low`, `available=True`. This lets UIs and the assistant degrade gracefully and communicate confidence to users.
