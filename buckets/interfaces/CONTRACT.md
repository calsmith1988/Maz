# Contract

## API Gateway

- Accepts authenticated requests.
- Validates request DTOs.
- Returns contract-shaped responses only.

## Slack Gateway

- Handles mention/message/action callbacks.
- Normalizes events into orchestration commands.
- Does not execute business logic directly.

## Web App

- Consumes read-model APIs.
- Uses bounded payloads suitable for dashboards.
- Never depends on raw report storage shape.
