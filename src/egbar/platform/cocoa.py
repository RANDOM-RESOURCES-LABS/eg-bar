"""pyobjc modules loaded by name. pyobjc builds its symbols at run time, so type checkers cannot see them; going
through these keeps the rest of the code checked. macOS only."""

from __future__ import annotations

import importlib
from typing import Any


def appkit() -> Any:
    return importlib.import_module("AppKit")


def foundation() -> Any:
    return importlib.import_module("Foundation")


def user_notifications() -> Any:
    return importlib.import_module("UserNotifications")
