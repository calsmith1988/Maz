# Contract

## Input

- Raw ingestion artifacts + ingestion metadata.

## Output

- Canonical dimensions (`dim_*`)
- Canonical facts (`fact_*_day`)
- Quality metadata (`coverage_pct`, anomalies, missing spans)

## Canonical Guarantees

- Time grain defaults to daily.
- Numeric fields use stable types.
- Required IDs are always present or explicitly null with reason.
- Derived metrics match `contracts` bucket definitions.

## Compatibility Rule

Adding source columns is non-breaking.
Changing canonical field semantics is breaking.
