# Decisions

## D-101: Keep v3 report pipeline

Retain current report request/poll/download shape because it is already battle-tested.

## D-102: Keep adsApi v1 write/query compatibility

Existing execution and query patterns rely on `/adsApi/v1/*`. Do not break this during rebuild.

## D-103: Region routing is mandatory

NA/EU/FE endpoint mapping must exist from day one. Earlier US-only assumptions caused gaps.

## D-104: Retry + duplicate handling by default

425 duplicate and 429/rate-limit behavior must be first-class, not optional.
