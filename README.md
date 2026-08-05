# Longe — Prompt Iteration Harness

A fixture-driven tool for iterating LLM prompts against reproducible inputs. The name is from
*longeing* (classical horsemanship): working a horse in controlled circles on a long line —
period-correct with Avenor, the right semantic for "controlled evaluative repetition."

## Quick start

```bash
uv sync
uv run longe registry add fixtures smoke ./examples/fixtures
uv run longe run smoke/avenor-smoke
uv run longe line
```

The smoke fixture drives Avenor against a one-phase "say hello" loop and records the run to
`~/.longe/index.db` plus `examples/fixtures/avenor-smoke/runs/<run-id>/`.

### Requirements

- Python 3.11+ (`uv sync` installs everything else)
- `avenor` on `$PATH` for the bundled driver — see [`~/Code/avenor`](../avenor)
- An OpenAI API key in `OPENAI_API_KEY` if the loop calls a real model

## CLI

```
longe run <fixture> [--prompt=path] [--driver=auto|<name>] [--no-cache]
longe line [<run-id>]
longe score <run-id>
longe registry add <kind> <namespace> <path>   # kind ∈ {fixtures, schemas}
```

`<fixture>` accepts either a `<namespace>/<name>` short ref (resolved via `~/.longe/registry.yaml`)
or a path. The registry lives at `~/.longe/registry.yaml`; the run index lives at `~/.longe/index.db`;
the output cache lives at `~/.longe/cache/runs/<config_hash>/<trial_idx>/`.

Stage 2 adds `longe rescore` and automated `strict-json` / `umpire`
evaluators. Stage 3 adds `whip` / `halt`. A Stage 4 slice is available now:
`gist` can score a run through a local OpenAI-compatible judge; reporting and
additional judge backends remain deferred.

## Stage status

| Stage | Status | Notes |
|---|---|---|
| 0 — Pre-flight | Done | Avenor PR #12 landed (`session.end.usage` surfaces tokens). Prism + litellm-gateway verifications deferred to the stage that needs them. |
| 1 — Skeleton | Smoke green | `longe run smoke/avenor-smoke` produces `exit=0`, ~6.5s, populated `input_tokens` / `output_tokens` / `total_tokens` from the Avenor event stream. First real fixture (umpire-bot verify prompt) pending — see [`agents/umpire-bot-longe-fixtures.md`](../_notes/plans/agents/umpire-bot-longe-fixtures.md). |
| 2 — Plugin discovery + automated scoring | Not started | Driver entry-point loader, `strict-json` + `umpire` evaluators, `rescore`, `cost_usd` pricing table, cache-failed-run guard. |
| 3 — Variance + comparison UX | Not started | `whip`, `diff`, `halt`. |
| 4 — Judge + reporting | Partial | Local OpenAI-compatible `gist` evaluator is available; other judge backends and `report` remain. |

## Local `gist` scoring

A fixture can ask one local judge call to fill every field in its score schema:

```yaml
evaluator: gist
score_schema: ./schemas/code-comments.yaml
judge:
  backend: local
  base_url: http://localhost:4000/v1
  model: nemotron-ultra
  timeout: 300
  max_tokens: 8192
```

The score schema must declare a judge prompt relative to the schema file:

```yaml
judge_prompt: judges/code-comments.md
fields:
  valid_findings:  { type: count }
  estimated_recall: { type: score, range: [0, 1] }
```

`gist` sends the schema-owned rubric, expected fixture material, driver output,
and UTF-8 artefacts in one request. It validates field names, primitive types,
and ranges, retries malformed output once, and records both attempts in
`runs/<run-id>/judge.json`. Only `backend: local` is currently supported.

## Architecture (one paragraph)

A `Driver` knows how to invoke one runtime against a fixture and return a `RunResult` (stdout,
stderr, exit code, duration, artefacts, tokens, cost, sampling, driver-specific blob). The `Runner`
owns the workspace lifecycle (`/tmp/longe-<run-id>/`) and passes the materialised path to the
driver. A `CompositeRecorder([FilesystemRecorder, SQLiteRecorder])` streams events to both `runs/`
and SQLite. Longe core ships only the protocol and the `AvenorDriver` — third-party drivers
register via the `longe.drivers` entry-point group (Stage 2). See
[`prompt-iterator.md`](../_notes/plans/prompt-iterator.md) for the full design.

## Layout

```
src/longe/
├── cli.py              # typer entry, subcommand dispatch
├── drivers/
│   ├── base.py         # Driver protocol + RunResult
│   └── avenor.py       # the only built-in driver
├── fixture.py          # longe.yaml load, seed materialisation
├── registry.py         # ~/.longe/registry.yaml — fixtures + schemas
├── runner.py           # working-dir lifecycle, capture, recorder fan-out
├── store.py            # SQLite index
├── recorder.py         # Recorder protocol + FS + SQLite recorders
└── eval/
    ├── none_.py
    └── manual.py
```

## Development

```bash
uv sync
uv run pytest tests/
uv run ruff check
uv run ruff format --check
```

Tests mock the driver layer; real avenor invocations are reserved for the smoke fixture under
`examples/fixtures/`.
