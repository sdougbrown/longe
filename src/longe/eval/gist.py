"""Schema-aware LLM judge for fuzzy evaluation scores.

The first implementation deliberately supports only a local OpenAI-compatible
endpoint. One consolidated request scores every judge-owned field; malformed
or out-of-schema output is retried once and both attempts are recorded.
"""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from longe.drivers.base import RunResult
from longe.fixture import Fixture
from longe.schema import (
    ScoreFieldDef,
    judge_prompt_path,
    load_schema,
    resolve_schema_path,
    validate_scores,
)

MAX_JUDGE_INPUT_BYTES = 1024 * 1024
DEFAULT_TIMEOUT_SECONDS = 120.0
MEASURED_FIELDS = {"cost_usd"}


class JudgeError(RuntimeError):
    """The judge request or its structured response was invalid."""


def evaluate(
    fixture: Fixture,
    result: RunResult,
    *,
    run_dir: Path | None = None,
) -> dict[str, Any]:
    """Score one run with a consolidated judge call, retrying once."""
    if not fixture.score_schema:
        raise JudgeError("gist requires score_schema")
    schema_path = resolve_schema_path(fixture.score_schema, fixture.path)
    if not schema_path.is_file():
        raise JudgeError(f"score schema not found: {fixture.score_schema}")
    schema = load_schema(schema_path)
    prompt_path = judge_prompt_path(schema)
    if prompt_path is None:
        raise JudgeError(f"score schema {schema_path} does not declare judge_prompt")
    if not prompt_path.is_file():
        raise JudgeError(f"judge prompt not found: {prompt_path}")

    judge = fixture.judge or {}
    if not judge:
        raise JudgeError("gist requires a judge: block")
    backend = str(judge.get("backend", ""))
    if backend != "local":
        raise JudgeError(
            f"unsupported gist judge backend {backend!r}; only 'local' is currently available"
        )
    base_url = str(judge.get("base_url", "http://localhost:4000/v1")).strip()
    model = str(judge.get("model", "")).strip()
    if not base_url or not model:
        raise JudgeError("gist local judge requires base_url and model")
    timeout = float(judge.get("timeout", DEFAULT_TIMEOUT_SECONDS))
    max_tokens = int(judge.get("max_tokens", 2048))
    if timeout <= 0 or max_tokens <= 0:
        raise JudgeError("gist judge timeout and max_tokens must be positive")

    judged_fields = {
        name: definition
        for name, definition in schema.fields.items()
        if name not in MEASURED_FIELDS
    }
    if not judged_fields:
        raise JudgeError("gist score schema has no judge-owned fields")
    measured_scores: dict[str, Any] = {}
    if "cost_usd" in schema.fields:
        if result.cost_usd is None:
            raise JudgeError(
                "score schema requires cost_usd but RunResult.cost_usd is unavailable"
            )
        cost_errors = validate_scores(schema, {"cost_usd": result.cost_usd})
        if cost_errors:
            raise JudgeError("; ".join(cost_errors))
        measured_scores["cost_usd"] = result.cost_usd

    base_prompt = _build_prompt(
        fixture=fixture,
        result=result,
        rubric=prompt_path.read_text(),
        fields=judged_fields,
    )
    attempts: list[dict[str, Any]] = []
    scores: dict[str, Any] | None = None
    previous_errors: list[str] = []

    for attempt_number in range(1, 3):
        prompt = base_prompt
        if previous_errors:
            prompt += (
                "\n\nThe previous response failed validation:\n- "
                + "\n- ".join(previous_errors)
                + "\nReturn one corrected JSON object only."
            )
        raw = ""
        errors: list[str] = []
        usage: dict[str, Any] | None = None
        try:
            raw, usage = _call_local_judge(
                base_url=base_url,
                model=model,
                prompt=prompt,
                timeout=timeout,
                api_key=_resolve_api_key(judge),
                max_tokens=max_tokens,
            )
            decoded = _decode_json_object(raw)
            errors = validate_scores(schema, decoded, required=set(judged_fields))
            measured_names = MEASURED_FIELDS & set(decoded)
            if measured_names:
                errors.extend(
                    f"field {name!r} is measured by longe and must not be returned by the judge"
                    for name in sorted(measured_names)
                )
            if not errors:
                scores = decoded
        except (JudgeError, ValueError, TypeError, json.JSONDecodeError) as exc:
            errors = [str(exc)]

        attempts.append(
            {
                "attempt": attempt_number,
                "raw_response": raw,
                "valid": not errors,
                "validation_errors": errors,
                "usage": usage,
            }
        )
        if scores is not None:
            break
        previous_errors = errors

    if scores is not None:
        scores.update(measured_scores)

    record = {
        "backend": backend,
        "model": model,
        "schema": str(schema_path),
        "outcome": "success" if scores is not None else "failed",
        "attempts": attempts,
        "scores": scores,
    }
    if run_dir is not None:
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "judge.json").write_text(json.dumps(record, indent=2) + "\n")

    if scores is None:
        raise JudgeError(
            "judge failed after 2 attempts: "
            + "; ".join(previous_errors or ["unknown error"])
        )
    return scores


def _build_prompt(
    *,
    fixture: Fixture,
    result: RunResult,
    rubric: str,
    fields: dict[str, ScoreFieldDef],
) -> str:
    field_json = {
        name: definition.model_dump(exclude_none=True)
        for name, definition in fields.items()
    }
    sections = [
        rubric.strip(),
        "Return exactly one JSON object with these score fields and no Markdown:\n"
        + json.dumps(field_json, sort_keys=True),
    ]
    if fixture.notes:
        sections.append("Fixture notes:\n" + fixture.notes)
    if fixture.expected is not None and fixture.expected.exists():
        sections.append(
            "Expected material / ground truth:\n" + _render_path(fixture.expected)
        )
    sections.append("Driver stdout:\n" + (result.stdout or ""))
    sections.append("Driver stderr:\n" + (result.stderr or ""))
    for path, data in sorted(result.artefacts.items(), key=lambda item: str(item[0])):
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:
            continue
        sections.append(f"Artefact {path}:\n{text}")

    rendered = "\n\n".join(sections)
    if len(rendered.encode("utf-8")) > MAX_JUDGE_INPUT_BYTES:
        raise JudgeError(
            f"judge input exceeds {MAX_JUDGE_INPUT_BYTES} bytes; narrow the fixture artefacts"
        )
    return rendered


def _render_path(path: Path) -> str:
    if path.is_file():
        return _render_file(path, path.name)
    return "\n".join(
        _render_file(child, str(child.relative_to(path)))
        for child in sorted(path.rglob("*"))
        if child.is_file()
    )


def _render_file(path: Path, display: str) -> str:
    try:
        text = path.read_text()
    except UnicodeDecodeError:
        return f'<file path="{display}" binary="true" />'
    return f'<file path="{display}">\n{text}\n</file>'


def _resolve_api_key(judge: dict[str, Any]) -> str | None:
    direct = judge.get("api_key")
    env_name = str(judge.get("api_key_env", "")).strip()
    if direct and env_name:
        raise JudgeError("judge api_key and api_key_env are mutually exclusive")
    if direct:
        return str(direct)
    if env_name:
        token = os.environ.get(env_name)
        if not token:
            raise JudgeError(f"judge api_key_env {env_name!r} is unset")
        return token
    return None


def _call_local_judge(
    *,
    base_url: str,
    model: str,
    prompt: str,
    timeout: float,
    api_key: str | None,
    max_tokens: int,
) -> tuple[str, dict[str, Any] | None]:
    endpoint = base_url.rstrip("/") + "/chat/completions"
    payload = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "response_format": {"type": "json_object"},
        "temperature": 0,
        "max_tokens": max_tokens,
    }
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            envelope = json.load(response)
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise JudgeError(f"local judge request failed: {exc}") from exc
    try:
        content = envelope["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise JudgeError(
            "local judge returned an invalid chat-completions envelope"
        ) from exc
    if not isinstance(content, str) or not content.strip():
        raise JudgeError("local judge returned empty assistant content")
    usage = envelope.get("usage")
    return content, usage if isinstance(usage, dict) else None


def _decode_json_object(raw: str) -> dict[str, Any]:
    text = raw.strip()
    if text.startswith("```") and text.endswith("```"):
        first_newline = text.find("\n")
        if first_newline >= 0:
            text = text[first_newline + 1 : -3].strip()
    try:
        decoded = json.loads(text)
    except json.JSONDecodeError as exc:
        raise JudgeError(f"judge response is not a JSON object: {exc.msg}") from exc
    if not isinstance(decoded, dict):
        raise JudgeError("judge response is not a JSON object")
    return decoded
