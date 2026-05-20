"""Fixture loader tests."""
from __future__ import annotations

from pathlib import Path

from longe.fixture import load_fixture


def test_load_simple_fixture(tmp_path: Path) -> None:
    d = tmp_path / "fx"
    d.mkdir()
    (d / "longe.yaml").write_text(
        "driver: avenor\nprompt: prompt.json\nworking_dir:\n  - seed: ./seed/\n"
    )
    (d / "prompt.json").write_text('{"loop": []}')
    (d / "seed").mkdir()
    (d / "seed" / "file.txt").write_text("seeded")
    f = load_fixture(d)
    assert f.driver == "avenor"
    assert f.prompt.name == "prompt.json"
    assert f.seed_dir is not None
    assert (f.seed_dir / "file.txt").read_text() == "seeded"
