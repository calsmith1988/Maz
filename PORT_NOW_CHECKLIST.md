# Port-Now Checklist (Non-Technical Friendly)

Use this checklist to avoid carrying unnecessary code while still keeping what works.

## 1) Copy first (high confidence)

- Amazon Ads ingestion reliability logic:
  - token refresh
  - report request/poll/download
  - retry/backoff/duplicate handling
- Region endpoint mapping (NA/EU/FE)
- Approval creation/resolution/revert patterns
- Scheduler timezone behavior
- Thread context persistence

## 2) Do not copy directly (refactor first)

- Monolithic orchestrator file logic
- Prompt-heavy agent internals that mix multiple concerns
- API endpoint handlers that contain business logic

## 3) Only copy if still needed

- One-off helper scripts that are not used in primary runtime
- Legacy prompt files with duplicated instructions
- Any old workaround where root cause is now fixed in architecture

## 4) Before carrying a file over, ask:

1. Which new bucket owns this?
2. Does it satisfy that bucket contract?
3. Is this behavior still needed for SaaS?
4. Is there a safer/smaller version to carry?

If any answer is "no/unclear", postpone the file.
