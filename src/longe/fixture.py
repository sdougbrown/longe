"""Fixture loader — parse longe.yaml and materialise working directory."""
from __future__ import annotations

import hashlib
import shutil
import subprocess
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field, field_validator


class ScoreFieldDef(BaseModel):
    """One field inside a score schema."""

    type: str  # count, score, bool, duration
    range: list[float] | None = None
    target: dict[str, Any] | None = None


class ScoreSchema(BaseModel):
    """Score schema definition, possibly extending a built-in."""

    extends: str | None = None
    fields: dict[str, ScoreFieldDef] = Field(default_factory=dict)


class Fixture(BaseModel):
    """ Parsed longe.yaml + resolved paths. """

    path: Path
    driver: str
    prompt: Path
    working_dir_directives: list[dict[str, Any]] = Field(default_factory=list)
    expected: Path | None = None
    expected_scores: dict[str, float | bool | int] = Field(default_factory=dict)
    evaluator: str = "none"
    score_schema: str | None = None
    scoring: dict[str, Any] = Field(default_factory=dict)
    notes: str = ""
    driver_config: dict[str, Any] = Field(default_factory=dict)
    judge: dict[str, Any] | None = None
    _raw: dict[str, Any] | None = None

    @field_validator("prompt", "expected", mode="before")
    @classmethod
    def _resolve_path(cls, v: Any, info) -> Any:  # noqa: ANN001
        if v is None:
            return None
        if info.data.get("path"):
            return (Path(info.data["path"]) / v).resolve()
        return Path(v).resolve()

    @property
    def seed_dir(self) -> Path | None:
        for d in self.working_dir_directives:
            if "seed" in d:
                return (self.path / d["seed"]).resolve()
        return None

    @property
    def git_clone_directives(self) -> list[dict[str, str]]:
        return [d["git_clone"] for d in self.working_dir_directives if "git_clone" in d]

    @property
    def timeout(self) -> int:
        return self.driver_config.get("timeout", 300)

    def materialise_work_dir(self, target: Path) -> Path:
        """Materialise the fixture's working directory into *target*.

        Applies seed and git_clone directives.
        """
        if target.exists():
            shutil.rmtree(target)
        target.mkdir(parents=True)

        # Seed
        seed = self.seed_dir
        if seed and seed.exists():
            for item in seed.iterdir():
                dest = target / item.name
                if item.is_dir():
                    shutil.copytree(item, dest)
                else:
                    shutil.copy2(item, dest)

        # Git clone (cached at ~/.longe/cache/<repo>/<sha>/)
        for gc in self.git_clone_directives:
            repo = gc["repo"]
            sha = gc["sha"]
            cache = Path.home() / ".longe" / "cache" / _cache_key_for_repo(repo) / sha
            if not cache.exists():
                cache.parent.mkdir(parents=True, exist_ok=True)
                subprocess.run(
                    ["git", "clone", "--bare", repo, str(cache)],
                    check=True,
                )
                subprocess.run(
                    ["git", "-C", str(cache), "worktree", "add", str(cache / "wt"), sha],
                    check=True,
                )
            wt = cache / "wt"
            for item in wt.iterdir():
                dest = target / item.name
                if dest.exists():
                    continue
                if item.is_dir():
                    shutil.copytree(item, dest)
                else:
                    shutil.copy2(item, dest)

        return target


def load_fixture(fixture_dir: str | Path) -> Fixture:
    d = Path(fixture_dir).resolve()
    yaml_path = d / "longe.yaml"
    if not yaml_path.exists():
        raise FileNotFoundError(f"Fixture missing longe.yaml: {yaml_path}")
    raw = yaml.safe_load(yaml_path.read_text())
    working_dir = raw.pop("working_dir", [])
    driver = raw.pop("driver", "avenor")
    prompt = raw.pop("prompt", "")
    expected = raw.pop("expected", None)
    expected_scores = raw.pop("expected_scores", {})
    evaluator = raw.pop("evaluator", "none")
    score_schema = raw.pop("score_schema", None)
    scoring = raw.pop("scoring", {})
    notes = raw.pop("notes", "")
    driver_config = raw.pop(driver, {})
    judge = raw.pop("judge", None)
    return Fixture(
        path=d,
        driver=driver,
        prompt=Path(prompt),
        working_dir_directives=working_dir,
        expected=Path(expected) if expected else None,
        expected_scores=expected_scores,
        evaluator=evaluator,
        score_schema=score_schema,
        scoring=scoring,
        notes=notes,
        driver_config=driver_config,
        judge=judge,
        _raw=raw,
    )


def _cache_key_for_repo(repo_url: str) -> str:
    return hashlib.sha256(repo_url.encode()).hexdigest()[:16]
