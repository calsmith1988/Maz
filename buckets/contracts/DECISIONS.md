# Decisions

## D-001: Contracts-first architecture

Adopted because the existing system has many working parts and fast iteration history. Contracts prevent accidental regressions during modular rebuild.

## D-002: Explicit uncertainty and coverage

Adopted because earlier failures were often caused by incomplete data being treated as complete.

## D-003: Bounded payloads

Adopted because LLM context instability appeared when too much raw report data was passed through prompts.

## D-004: Version every schema

Adopted to support safe migration and avoid "silent breakage" when buckets evolve independently.
