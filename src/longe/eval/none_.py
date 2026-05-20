"""No-op evaluator — leaves all scores null."""
from __future__ import annotations

from longe.drivers.base import RunResult
from longe.fixture import Fixture


def evaluate(fixture: Fixture, result: RunResult) -> dict[str, None]:  # noqa: ARG001
    return {}
