# Decisions

## D-701: Thin interfaces, thick services

Transport layers stay simple and stable.

## D-702: Preserve Slack-first operational workflow

Approval and response loops remain Slack-native while API/web provide observability and config control.

## D-703: Strict DTO validation

Invalid inputs fail fast at interface boundaries to protect downstream buckets.
