"""Every data source: a name, how often it runs, a hard timeout and a function returning a SourceResult.

A source never raises to the collector (the collector still guards it): it returns SourceResult.fail with a plain
sentence, and the screen shows that part as unknown while every other part keeps working."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from egbar.config import Config
from egbar.model import SourceResult
from egbar.state import State


def obj(v: Any) -> dict[str, Any]:
    """v if it is a JSON object, else an empty one (tools' JSON can be anything)."""
    return v if isinstance(v, dict) else {}


def arr(v: Any) -> list[Any]:
    return v if isinstance(v, list) else []


@dataclass(frozen=True)
class Context:
    config: Config
    state: State


@dataclass(frozen=True)
class Source:
    name: str
    timeout: float
    check: Callable[[Context], SourceResult]

    def interval(self, cfg: Config) -> int:
        return int(getattr(cfg.intervals, self.name))


def all_sources() -> list[Source]:
    from egbar.sources import (
        agent_deck,
        balances,
        claude_plan,
        claude_sessions,
        clis,
        forge_ssh,
        local_models,
        model_servers,
        opencode,
        opencode_usage,
        proxy_routes,
        tailscale,
        update_check,
        usage_log,
    )

    return [
        Source("proxy_routes", 6, proxy_routes.check),
        Source("local_models", 6, local_models.check),
        Source("forge", 22, forge_ssh.check),
        Source("usage_log", 10, usage_log.check),
        Source("claude_plan", 5, claude_plan.check),
        Source("claude_sessions", 5, claude_sessions.check),
        Source("opencode", 20, opencode.check),
        Source("opencode_usage", 22, opencode_usage.check),
        Source("agent_deck", 18, agent_deck.check),
        Source("clis", 8, clis.check),
        Source("balances", 10, balances.check),
        Source("model_servers", 8, model_servers.check),
        Source("tailscale", 8, tailscale.check),
        Source("update_check", 25, update_check.check),
    ]
