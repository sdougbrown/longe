# Longe — Prompt Iteration Harness

A fixture-driven tool for iterating LLM prompts against reproducible inputs.

## Quick start

```bash
uv run longe run examples/fixtures/avenor-smoke
```

## CLI

- `longe run <fixture>` — one pass
- `longe line [run-id]` — show run trace
- `longe score <run-id>` — manual backfill scores
- `longe registry add <namespace> <path>` — short-name resolution

## Stage status

- Stage 0 (Pre-flight) — Done. Avenor flags confirmed. Missing: Prism repo, litellm-gateway, token/cost surfacing in Avenor, umpire-bot fixtures.
- Stage 1 (Skeleton) — In progress. Driver protocol, Fixture loader, Registry, Runner, Recorder, SQLite store, CLI skeleton, smoke fixture.
