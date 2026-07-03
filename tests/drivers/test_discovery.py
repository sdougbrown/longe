"""Driver resolution: built-ins and entry points."""
from __future__ import annotations

import pytest

from longe.drivers.avenor import AvenorDriver
from longe.drivers.discovery import available_drivers, resolve_driver


def test_builtin_avenor_resolves() -> None:
    assert isinstance(resolve_driver("avenor"), AvenorDriver)


def test_unknown_driver_raises_with_known_names() -> None:
    with pytest.raises(LookupError, match="avenor"):
        resolve_driver("does-not-exist")


def test_available_drivers_includes_builtins() -> None:
    assert available_drivers()["avenor"] == "built-in"
