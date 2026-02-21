# Read Models

## Purpose

Provide fast, bounded, query-friendly views for UI, Slack summaries, and assistant responses.

## Owns

- Snapshot tables and summary views.
- Lightweight rollups (daily, weekly, monthly).
- "Top offenders/top performers" style outputs.

## Critical Lesson Applied

Raw report payloads are too heavy/noisy for LLM routing and user-facing responses. Read models intentionally compress information to stable, token-safe shapes.
