"""Registry resolver tests."""
from __future__ import annotations

from pathlib import Path

import pytest

from longe import registry


def test_resolve_fixture_short_name(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "fixtures"
    root.mkdir()
    monkeypatch.setattr(
        registry,
        "_load",
        lambda: {"fixtures": {"umpire": str(root)}, "schemas": {}},
    )
    p = registry.resolve("umpire/pr-123")
    assert p == root / "pr-123"


def test_resolve_schema_appends_yaml(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "schemas"
    root.mkdir()
    monkeypatch.setattr(
        registry,
        "_load",
        lambda: {"fixtures": {}, "schemas": {"rereview": str(root)}},
    )
    p = registry.resolve("rereview/classification", kind="schemas")
    assert p == root / "classification.yaml"


def test_resolve_schema_keeps_existing_yaml_path(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "schemas"
    root.mkdir()
    (root / "custom.yaml").write_text("fields: {}")
    monkeypatch.setattr(
        registry,
        "_load",
        lambda: {"fixtures": {}, "schemas": {"rereview": str(root)}},
    )
    p = registry.resolve("rereview/custom.yaml", kind="schemas")
    assert p == root / "custom.yaml"


def test_resolve_unknown_namespace_falls_through(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(registry, "_load", lambda: {"fixtures": {}, "schemas": {}})
    p = registry.resolve("/abs/path")
    assert p == Path("/abs/path")


def test_validate_kind() -> None:
    with pytest.raises(ValueError):
        registry.add_registry("bogus", "ns", "/x")  # type: ignore[arg-type]
