"""Driver resolution: built-ins first, then `longe.drivers` entry points.

Third-party drivers (e.g. Prism's) ship in their own packages and register via:

    [project.entry-points."longe.drivers"]
    prism = "prism.longe_driver:PrismDriver"

They resolve here when the consumer package is installed in the same venv.
"""
from __future__ import annotations

from importlib.metadata import entry_points

from longe.drivers.avenor import AvenorDriver
from longe.drivers.base import Driver

_BUILTINS: dict[str, type] = {"avenor": AvenorDriver}


def available_drivers() -> dict[str, str]:
    """Map of driver name -> origin ("built-in" or the entry-point value)."""
    out = {name: "built-in" for name in _BUILTINS}
    for ep in entry_points(group="longe.drivers"):
        out.setdefault(ep.name, ep.value)
    return out


def resolve_driver(name: str) -> Driver:
    """Instantiate the driver *name*. Built-ins shadow entry points.

    Raises LookupError naming the known drivers when nothing matches, so the
    CLI can surface an actionable message.
    """
    if name in _BUILTINS:
        return _BUILTINS[name]()
    for ep in entry_points(group="longe.drivers"):
        if ep.name == name:
            return ep.load()()
    known = ", ".join(sorted(available_drivers())) or "none"
    raise LookupError(f"Driver '{name}' not found (known: {known})")
