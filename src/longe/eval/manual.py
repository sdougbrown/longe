"""Manual evaluator — opens $EDITOR so user can score after run."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from longe.drivers.base import RunResult
from longe.fixture import Fixture
from longe.schema import ScoreSchema, load_schema, template_for_manual


def evaluate(fixture: Fixture, result: RunResult) -> dict[str, None]:  # noqa: ARG001
    return {}


def open_editor_for_scoring(
    run_id: str,  # noqa: ARG001
    schema_path: str | Path | None,
) -> dict[str, Any] | None:
    """Open $EDITOR against a JSON template derived from *schema_path*.

    If *schema_path* is None, the template is empty — the user fills in keys themselves.
    """
    if schema_path is None:
        template: dict[str, Any] = {}
    else:
        schema = load_schema(schema_path)
        template = template_for_manual(schema)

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
