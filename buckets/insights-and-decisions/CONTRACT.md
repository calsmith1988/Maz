# Contract

## Input

- Decision feature tables and client targets.

## Output

- `recommendations[]`
- `change_candidates[]`
- `risk_flags[]`
- `summary`

Each item includes:

- stable identifier
- reason code
- metric evidence
- expected impact
- uncertainty

## Safety Rule

If coverage or significance thresholds are not met, produce `monitor`/`hold` outcomes rather than actionable changes.
