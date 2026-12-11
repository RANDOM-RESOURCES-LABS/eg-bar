"""Plain data the whole app passes around: source results in, one Status out (same contract as the old JSON)."""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, field
from typing import Any, Literal

Level = Literal["good", "warn", "bad", "quiet", "plain", "best"]
ActionKind = Literal["url", "claude_app", "opencode_app", "terminal", "agent_deck", "opencode_session", "update"]


@dataclass(frozen=True)
class Action:
    """Something a click opens. Targets are data only; platform code turns them into a safe argv."""

    kind: ActionKind
    target: str = ""
    cwd: str = ""
    label: str = "Open"


@dataclass(frozen=True)
class Line:
    text: str
    level: Level = "plain"
    detail: str = ""
    action: Action | None = None
    sub: bool = False  # drawn indented under the line above (a route, a session)
    meter: int | None = None  # 0-100: a thin bar under the text (plan use, NVIDIA per minute)
    low: bool = False  # a balance or allowance running low: a small stack of coins beside the text
    item: str = ""  # the item (egbar.items) this line belongs to; hidden with it


@dataclass(frozen=True)
class Problem:
    text: str
    fix: str = ""
    item: str = ""  # hidden with its item; empty = always shown


@dataclass(frozen=True)
class Notice:
    """Worth knowing but not broken (a balance running low): shown in the panel until dismissed, never turns the
    menu bar red. `key` names the condition; a dismissed key stays hidden until the condition clears."""

    key: str
    text: str
    detail: str = ""
    action: Action | None = None


@dataclass(frozen=True)
class ItemView:
    """One item as the screens need it: setup, Settings and the Found card."""

    key: str
    name: str
    section: str
    about: str
    found: bool
    shown: bool
    asking: bool  # found, not decided yet, not put off: the Found card asks about it


@dataclass(frozen=True)
class Event:
    t: float
    text: str
    kind: Literal["started", "cleared"]


@dataclass(frozen=True)
class Section:
    key: str
    title: str
    lines: list[Line]


@dataclass(frozen=True)
class Link:
    label: str
    url: str


@dataclass
class SourceResult:
    """What one source read. ok=False means unknown; `error` is a plain sentence for the screen."""

    name: str
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    error: str = ""
    checked_at: float = field(default_factory=time.time)

    @classmethod
    def fail(cls, name: str, error: str, **data: Any) -> SourceResult:
        return cls(name=name, ok=False, data=dict(data), error=error)


@dataclass
class Status:
    ts: float
    title: str
    level: Level
    problems: list[Problem]
    events: list[Event]
    sections: list[Section]
    forge_up: bool
    links: list[Link]
    update: Action | None = None
    notices: list[Notice] = field(default_factory=list)
    items: list[ItemView] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return asdict(self)
