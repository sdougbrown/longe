"""Recorder protocol + implementations."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from longe.store import Store


@dataclass
class RunEvent:
    event: str
    run_id: str
    payload: dict[str, Any] = field(default_factory=dict)
    ts: str = ""


class Recorder(Protocol):
    def record(self, event: RunEvent) -> None: ...


class FilesystemRecorder:
    """Writes events.ndjson + artefact files under fixture/runs/<id>/."""

    def __init__(self, runs_dir: Path) -> None:
        self.runs_dir = runs_dir

    def record(self, event: RunEvent) -> None:
        run_dir = self.runs_dir / event.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        path = run_dir / "events.ndjson"
        with path.open("a") as f:
            f.write(json.dumps({"event": event.event, **event.payload}) + "\n")
        # Also write artefacts when payload carries them
        if event.event == "artefact":
            rel = event.payload.get("path", "")
            data = event.payload.get("data", b"")
            (run_dir / rel).write_bytes(data)


class SQLiteRecorder:
    """Inserts / updates the SQLite run row."""

    def __init__(self, store: Store) -> None:
        self.store = store

    def record(self, event: RunEvent) -> None:
        if event.event == "run.start":
            p = event.payload
            self.store.insert_run(
                run_id=event.run_id,
                config_hash=p["config_hash"],
                fixture_path=p["fixture_path"],
                driver=p["driver"],
                prompt_sha=p["prompt_sha"],
                seed_sha=p["seed_sha"],
                trial_idx=p.get("trial_idx", 0),
            )
        elif event.event == "run.finish":
            p = event.payload
            self.store.finish_run(
                run_id=event.run_id,
                exit_code=p["exit_code"],
                duration=p["duration"],
                cost_usd=p.get("cost_usd"),
                prompt_tokens=p.get("prompt_tokens"),
                completion_tokens=p.get("completion_tokens"),
                sampling=p.get("sampling"),
                scores=p.get("scores"),
                status=p.get("status", "done"),
            )


class CompositeRecorder:
    def __init__(self, recorders: list[Recorder]) -> None:
        self.recorders = recorders

    def record(self, event: RunEvent) -> None:
        for r in self.recorders:
            r.record(event)
