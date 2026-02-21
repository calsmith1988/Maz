# Ingestion: Amazon Ads

## Purpose

Acquire Amazon Ads data reliably and store raw artifacts + metadata.

## Owns

- OAuth refresh token flow.
- Report request/poll/download lifecycle.
- Region endpoint routing (NA/EU/FE).
- Retries, backoff, duplicate report handling.
- Raw payload storage and ingestion logs.

## Must Keep From Current Codebase

- Reporting API v3 async flow for report generation.
- Existing write/query compatibility for `/adsApi/v1/*` operations.
- EU endpoints configured from day one (not US-only).
- 425 duplicate report handling and 429 retry logic.
- Delay + retry controls for report requests.

## Does Not Own

- Business recommendations.
- Prompting logic.
- Execution approvals.
