"""Manual evaluator — opens $EDITOR so user can score after run."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from typing import Any

from longe.drivers.base import RunResult
from longe.fixture import Fixture


def evaluate(fixture: Fixture, result: RunResult) -> dict[str, None]:  # noqa: ARG001
    return {}


def open_editor_for_scoring(run_id: str, schema_name: str | None) -> dict[str, Any] | None:
    template: dict[str, Any] = {}
    editor = os.environ.get("EDITOR", "vi")
    fd, path = tempfile.mkstemp(suffix=".json")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(template, f, indent=2)
        subprocess.run([editor, path], check=False)
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None
    finally:
        os.unlink(path)
