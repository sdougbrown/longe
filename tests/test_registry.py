"""Registry resolver tests."""
from __future__ import annotations

from pathlib import Path

from longe import registry


def test_resolve_short_name(tmp_path: Path, monkeypatch) -> None:
    root = tmp_path / "fixtures"
    root.mkdir()
    monkeypatch.setattr(registry, "_load", lambda: {"registries": {"umpire": str(root)}})
    p = registry.resolve("umpire/pr-123")
    assert p == root / "pr-123"
