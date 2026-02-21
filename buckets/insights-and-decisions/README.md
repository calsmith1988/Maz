# Insights and Decisions

## Purpose

Turn decision-ready features into deterministic recommendations and risk flags.

## Owns

- Decision features (7d/14d/30d engineered signals).
- Rule evaluation and recommendation generation.
- Confidence scoring and explainability output.

## Key Rule

This bucket recommends actions as structured objects. It never executes them.

## Keep From Current Codebase

- Spend-weighted prioritization.
- Threshold-based deterministic checks where possible.
- Structured outputs that can be reviewed and approved downstream.
