# Interfaces

## Purpose

Expose system capabilities through transport-specific adapters while keeping business logic out of interface code.

## Owns

- API gateway interface.
- Slack gateway interface.
- Web app interface contracts.

## Rule

Interfaces are thin adapters. They call bucket services through contracts and do not implement core business logic.

## Keep From Current Codebase

- Slack interactive approval flow.
- API routes for health, tasks, approvals, config, schedules, traces.
- Web pages built around polling read models and trace streams.
