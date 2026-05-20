"""Fixture registry — short-name addressing via ~/.longe/registry.yaml."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


REGISTRY_PATH = Path.home() / ".longe" / "registry.yaml"


def _load() -> dict[str, Any]:
    if not REGISTRY_PATH.exists():
        return {"registries": {}}
    return yaml.safe_load(REGISTRY_PATH.read_text()) or {"registries": {}}


def _save(data: dict[str, Any]) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(yaml.dump(data, default_flow_style=False))


def resolve(fixture_arg: str) -> Path:
    """Resolve a fixture argument to an absolute Path.

    Supports ``namespace/name`` short refs or raw paths.
    """
    if "/" not in fixture_arg:
        # Treat as raw path
        return Path(fixture_arg).resolve()
    reg = _load()
    registries = reg.get("registries", {})
    parts = fixture_arg.split("/", 1)
    ns = parts[0]
    rest = parts[1] if len(parts) > 1 else ""
    if ns in registries:
        root = Path(registries[ns]).expanduser().resolve()
        return root / rest
    return Path(fixture_arg).resolve()


def add_registry(namespace: str, path: str) -> None:
    data = _load()
    data.setdefault("registries", {})[namespace] = str(Path(path).expanduser().resolve())
    _save(data)


def remove_registry(namespace: str) -> None:
    data = _load()
    data.setdefault("registries", {}).pop(namespace, None)
    _save(data)


def list_registries() -> dict[str, str]:
    return dict(_load().get("registries", {}))
