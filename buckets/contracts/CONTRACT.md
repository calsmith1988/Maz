# Contract Rules

## Global Envelope (all tool/data outputs)

Every tool-like response must include:

- `schema_version` (string)
- `time_window` (`start`, `end`, timezone assumptions)
- `coverage_pct` (0-100)
- `row_limit_applied` (boolean)
- `uncertainty` (`low|medium|high`)
- `provenance` (source tables/files/jobs)

## Versioning

- Backward-compatible changes: minor version bump.
- Breaking changes: major version bump + migration note required.

## Metric Canonicalization

Definitions must be explicit and immutable per version:

- `acos = spend / sales`
- `cpc = spend / clicks`
- `ctr = clicks / impressions`
- `cvr = orders / clicks`

If a metric definition changes, create a new version. Never silently redefine.

## Data Completeness

Any downstream recommendation/execution contract must surface whether data was partial.
No recommendation is "high confidence" without acceptable `coverage_pct`.
