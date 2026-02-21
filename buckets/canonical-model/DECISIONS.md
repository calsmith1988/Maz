# Decisions

## D-201: Canonical over report-specific logic

Adopted to prevent repeated coupling to changing report schemas.

## D-202: Expanded metric surface from start

Current codebase grew from a small metric subset to richer columns. New build starts with full metric coverage rather than incremental patching.

## D-203: Completeness as first-class metadata

Canonical output carries data-quality flags to prevent false confidence downstream.

## D-204: Immutable metric definitions per version

`acos = spend / sales`, `cpc = spend / clicks`, `ctr = clicks / impressions`, `cvr = orders / clicks`. Functions in `metrics.py` return None when denominator is zero (signals insufficient data). Contract tests enforce these formulae.

## D-205: Field-mapping layer for report harmonization

Transform functions accept multiple raw field name variants (e.g. `campaignId`, `campaign_id`). This prevents breakage when Amazon changes report column names across API versions and keeps transform logic isolated from consumers.

## D-206: In-memory canonical store as initial persistence

`CanonicalStore` provides queryable, aggregatable storage. Production will swap in SQL/warehouse adapter via same interface (protocol-based DI at app layer).
