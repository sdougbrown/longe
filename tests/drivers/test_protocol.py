"""Protocol meta-test — every driver must behave like FakeDriver baseline."""
from __future__ import annotations

from pathlib import Path

import pytest

from longe.drivers.fake import FakeDriver
from longe.fixture import load_fixture


def make_test_fixture(tmp_path: Path):
    d = tmp_path / "fixture"
    d.mkdir()
    (d / "longe.yaml").write_text(
        "driver: fake\nprompt: prompt.json\nworking_dir:\n  - seed: ./seed/\n"
    )
    (d / "prompt.json").write_text('{"loop": []}')
    (d / "seed").mkdir()
    (d / "seed" / "input.txt").write_text("hello")
    return load_fixture(d)


def test_fake_driver_returns_run_result(tmp_path: Path) -> None:
    fixture = make_test_fixture(tmp_path)
    driver = FakeDriver()
    result = driver.run(fixture, fixture.prompt, tmp_path / "work")
    assert result.exit_code == 0
    assert result.stdout == "fake stdout"


def test_fake_driver_exit_code_override(tmp_path: Path) -> None:
    fixture = make_test_fixture(tmp_path)
    driver = FakeDriver()
    driver.desired_exit_code = 1
    result = driver.run(fixture, fixture.prompt, tmp_path / "work")
    assert result.exit_code == 1
