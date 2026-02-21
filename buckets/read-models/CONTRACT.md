# Contract

## Input

- Canonical model tables.

## Output

- Snapshot/read tables for:
  - account
  - campaign
  - keyword/target
  - search term
- Bounded result sets for assistant/UI consumption.

## Response Envelope

Every read output includes:

- `time_window`
- `coverage_pct`
- `row_limit_applied`
- `provenance`

## Hard Rule

No read model may require raw report parsing at query time.
