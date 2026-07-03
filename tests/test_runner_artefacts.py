"""Runner: directory prompts hash, driver artefacts survive the snapshot merge."""
from __future__ import annotations

from pathlib import Path

from longe.drivers.base import RunResult
from longe.fixture import load_fixture
from longe.runner import Runner, _prompt_sha
from longe.store import Store


class ArtefactDriver:
    """Returns an artefact directly (no work_dir writes), like a prism run."""

    name: str = "artefact-fake"

    def run(self, fixture, prompt, work_dir: Path) -> RunResult:  # noqa: ARG002
        return RunResult(
            stdout="",
            stderr="",
            exit_code=0,
            duration=0.0,
            artefacts={Path("review.json"): b'{"findings": []}'},
        )


def _make_fixture(tmp_path: Path, prompt_is_dir: bool):
    d = tmp_path / "fixture"
    d.mkdir()
    prompt_ref = "prompts/" if prompt_is_dir else "prompt.json"
    (d / "longe.yaml").write_text(f"driver: artefact-fake\nprompt: {prompt_ref}\n")
    if prompt_is_dir:
        (d / "prompts").mkdir()
        (d / "prompts" / "pathologist.md").write_text("variant")
    else:
        (d / "prompt.json").write_text("{}")
    return load_fixture(d)


def test_prompt_sha_handles_directories(tmp_path: Path) -> None:
    f = _make_fixture(tmp_path, prompt_is_dir=True)
    sha_before = _prompt_sha(f.prompt)
    (f.prompt / "pathologist.md").write_text("different variant")
    assert _prompt_sha(f.prompt) != sha_before


def test_driver_artefacts_survive_snapshot_merge(tmp_path: Path) -> None:
    f = _make_fixture(tmp_path, prompt_is_dir=False)
    runner = Runner(
        store=Store(db_path=tmp_path / "index.db"), cache_dir=tmp_path / "cache"
    )
    result = runner.run(f, ArtefactDriver(), f.prompt, no_cache=True)
    assert result.artefacts[Path("review.json")] == b'{"findings": []}'
    run_dirs = list((f.path / "runs").iterdir())
    assert any((rd / "review.json").exists() for rd in run_dirs if rd.is_dir())


def test_directory_prompt_run_records(tmp_path: Path) -> None:
    f = _make_fixture(tmp_path, prompt_is_dir=True)
    runner = Runner(
        store=Store(db_path=tmp_path / "index.db"), cache_dir=tmp_path / "cache"
    )
    result = runner.run(f, ArtefactDriver(), f.prompt, no_cache=True)
    assert result.exit_code == 0
