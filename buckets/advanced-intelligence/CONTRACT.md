# Contract

## Memory

- Input: user/thread/account events and approved decisions.
- Output: scoped context records with clear tenancy boundaries.

## Simulation

- Input: canonical/decision feature snapshots.
- Output: bounded forecasts with confidence/uncertainty and provenance.

## Evaluation

- Input: historical snapshots + rule versions.
- Output: reproducible metrics and regression flags.

## Hard Constraints

- Memory must be tenant-safe.
- Simulation output must not bypass policy/execution gates.
- Evaluation must be replayable and version-aware.
