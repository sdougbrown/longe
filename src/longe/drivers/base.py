"""Base driver protocol and shared models."""
from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class RunResult:
    """Captured output from a single driver invocation."""

    stdout: str
    stderr: str
    exit_code: int
    duration: float
    artefacts: dict[Path, bytes] = field(default_factory=dict)
    cost_usd: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    cached_read_tokens: int | None = None
    sampling: dict[str, Any] | None = None
    driver_specific: dict[str, Any] = field(default_factory=dict)


class Driver(Protocol):
    """Invoke one runtime against a fixture and return captured outputs."""

    name: str

    def run(self, fixture: "Fixture", prompt: str | Path, work_dir: Path) -> RunResult: ...


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def make_run_id(config_hash: str) -> str:
    """Unique run-id: ISO8601 + short config-hash."""
    ts = _utc_now().strftime("%Y-%m-%dT%H-%M-%S.%f")[:-3]
    return f"{ts}_{config_hash[:8]}"


def config_hash(fixture_path: Path, prompt_bytes: bytes, driver_name: str, seed_tree: bytes) -> str:
    """Deterministic hash over (prompt, fixture path, driver, seed)."""
    h = hashlib.sha256()
    h.update(prompt_bytes)
    h.update(str(fixture_path).encode())
    h.update(driver_name.encode())
    h.update(seed_tree)
    return h.hexdigest()
