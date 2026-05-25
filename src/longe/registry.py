"""Registry — short-name addressing for fixtures and schemas.

~/.longe/registry.yaml has two top-level keys:

    fixtures:
      umpire: ~/Code/umpire-bot/fixtures
    schemas:
      rereview: ~/Code/_notes/fixtures/rereview/schemas

Resolution: ``<namespace>/<name>`` → ``<registry[kind][namespace]>/<name>``
(``.yaml`` appended for schemas). Unknown namespace → fall through to treating
the argument as a path.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

import yaml

REGISTRY_PATH = Path.home() / ".longe" / "registry.yaml"

Kind = Literal["fixtures", "schemas"]
KINDS: tuple[Kind, ...] = ("fixtures", "schemas")


def _load() -> dict[str, dict[str, str]]:
    if not REGISTRY_PATH.exists():
        return {k: {} for k in KINDS}
    data = yaml.safe_load(REGISTRY_PATH.read_text()) or {}
    return {k: dict(data.get(k, {})) for k in KINDS}


def _save(data: dict[str, dict[str, str]]) -> None:
    REGISTRY_PATH.parent.mkdir(parents=True, exist_ok=True)
    REGISTRY_PATH.write_text(yaml.dump(data, default_flow_style=False))


def resolve(arg: str, kind: Kind = "fixtures") -> Path:
    """Resolve a short ref or raw path to an absolute Path.

    Fixtures resolve to a directory; schemas resolve to a yaml file (``.yaml``
    auto-appended if the resolved path doesn't already end in ``.yaml`` /
    ``.yml`` and doesn't exist as-is).
    """
    if "/" not in arg:
        return Path(arg).resolve()
    ns, _, rest = arg.partition("/")
    table = _load().get(kind, {})
    if ns not in table:
        return Path(arg).resolve()
    root = Path(table[ns]).expanduser().resolve()
    candidate = root / rest
    if kind == "schemas" and candidate.suffix not in (".yaml", ".yml") and not candidate.exists():
        candidate = candidate.with_suffix(".yaml")
    return candidate


def add_registry(kind: Kind, namespace: str, path: str) -> None:
    _validate_kind(kind)
    data = _load()
    data.setdefault(kind, {})[namespace] = str(Path(path).expanduser().resolve())
    _save(data)


def remove_registry(kind: Kind, namespace: str) -> None:
    _validate_kind(kind)
    data = _load()
    data.setdefault(kind, {}).pop(namespace, None)
    _save(data)


def list_registries(kind: Kind | None = None) -> dict[str, dict[str, str]]:
    """Return registries grouped by kind. If *kind* is given, only that kind."""
    data = _load()
    if kind is None:
        return data
    _validate_kind(kind)
    return {kind: dict(data.get(kind, {}))}


def _validate_kind(kind: str) -> None:
    if kind not in KINDS:
        raise ValueError(f"invalid registry kind {kind!r}; expected one of {KINDS}")
