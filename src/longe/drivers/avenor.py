"""Avenor driver — exec avenor run and capture artefacts from sentinel + events."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from longe.drivers.base import Driver, RunResult, config_hash, make_run_id


class AvenorDriver:
    """Exec `avenor run --loop-file <prompt> --dir <wd> ...`.

    Captures sentinel file, on-event NDJSON, and any new artefacts written
    to the working directory.
    """

    name: str = "avenor"

    def run(self, fixture: "Fixture", prompt: str | Path, work_dir: Path) -> RunResult:  # noqa: ARG001
        """Run avenor against the fixture.

        The ``prompt`` argument is the path to the loop config JSON.
        """
        prompt_path = Path(prompt).resolve()
        work_dir = Path(work_dir).resolve()
        run_id = make_run_id(config_hash(fixture.path, prompt_path.read_bytes(), self.name, b""))
        event_path = work_dir / f"events_{run_id}.ndjson"
        sentinel_path = work_dir / f"sentinel_{run_id}.json"

        cmd = [
            "avenor",
            "run",
            "--loop-file", str(prompt_path),
            "--dir", str(work_dir),
            "--auto-approve",
            "--sentinel-file", str(sentinel_path),
            "--on-event", str(event_path),
            "--run-id", run_id,
        ]
        if fixture.driver_config.get("model"):
            cmd += ["--model", fixture.driver_config["model"]]

        env = os.environ.copy()
        env["OPENAI_API_KEY"] = os.environ.get("OPENAI_API_KEY", "")
        start = os.times()[0] if hasattr(os, "times") else None
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            cwd=str(work_dir),
            env=env,
            timeout=fixture.timeout,
        )
        end = os.times()[0] if hasattr(os, "times") else start
        duration = (end - start) if (start and end) else 0.0

        stdout = proc.stdout
        stderr = proc.stderr
        exit_code = proc.returncode

        artefacts: dict[Path, bytes] = {}
        # Capture sentinel if it exists
        if sentinel_path.exists():
            artefacts[Path("sentinel.json")] = sentinel_path.read_bytes()

        # Capture event log if it exists
        if event_path.exists():
            artefacts[Path("events.ndjson")] = event_path.read_bytes()

        # Discover other new files in work_dir (excluding our own logs)
        for f in work_dir.iterdir():
            if f.name.startswith(f"events_{run_id}") or f.name.startswith(f"sentinel_{run_id}"):
                continue
            rel = f.relative_to(work_dir)
            # Only capture files, not directories, to keep it simple
            if f.is_file():
                artefacts[rel] = f.read_bytes()

        # Best-effort token/cost extraction — Avenor doesn't surface these yet (see pre-flight).
        cost_usd: float | None = None
        prompt_tokens: int | None = None
        completion_tokens: int | None = None
        sampling: dict[str, Any] | None = None

        if event_path.exists():
            for line in event_path.read_text().strip().splitlines():
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    continue
                fields = ev.get("fields", {})
                # Heuristic: if Avenor ever adds these fields they'll land here
                if "cost_usd" in fields:
                    cost_usd = float(fields["cost_usd"])
                if "prompt_tokens" in fields:
                    prompt_tokens = int(fields["prompt_tokens"])
                if "completion_tokens" in fields:
                    completion_tokens = int(fields["completion_tokens"])
                if "model" in fields:
                    if sampling is None:
                        sampling = {}
                    sampling["model"] = fields["model"]

        return RunResult(
            stdout=stdout,
            stderr=stderr,
            exit_code=exit_code,
            duration=duration,
            artefacts=artefacts,
            cost_usd=cost_usd,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            sampling=sampling,
            driver_specific={"cmd": cmd, "run_id": run_id},
        )
