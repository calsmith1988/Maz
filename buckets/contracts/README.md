# Contracts Bucket

## Purpose

Single source of truth for schemas and interfaces across all buckets.

## Owns

- Canonical entity schemas (account, profile, campaign, ad group, target, keyword, search term).
- Metric definitions (spend, sales, clicks, impressions, orders, CPC, CTR, CVR, ACoS).
- Tool I/O schemas.
- API DTO schemas.
- Event payload schemas.

## Does Not Own

- Business logic.
- Execution logic.
- Transport-layer implementation details.

## Why This Exists

The previous project evolved quickly and worked, but contract drift is now the biggest scale risk. This bucket is the control plane that keeps all other buckets interoperable.
