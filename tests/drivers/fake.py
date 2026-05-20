"""FakeDriver — canned RunResult for protocol meta-tests."""
from __future__ import annotations

from longe.drivers.base import Driver, RunResult


class FakeDriver:
    name: str = "fake"
    desired_exit_code: int = 0

    def run(self, fixture, prompt) -> RunResult:  # noqa: ARG001
        return RunResult(
            stdout="fake stdout",
            stderr="",
            exit_code=self.desired_exit_code,
            duration=0.1,
            artefacts={},
        )
