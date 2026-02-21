# Contract

## Input

- Valid account/profile context (`client`, `marketplace`, `profile_id`).
- Time window and report type set.

## Output

- Raw report artifact references.
- Ingestion status per report:
  - requested/accepted/failed
  - polling status
  - download status
- Metadata:
  - `schema_version`
  - `time_window`
  - `coverage_pct`
  - `provenance`

## Reliability Requirements

- Must be idempotent for duplicate requests.
- Must expose partial success clearly.
- Must preserve failure causes (request error vs timeout vs download error).
