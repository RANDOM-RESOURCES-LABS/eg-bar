"""Everything EG Bar can show, one switch each: what the owner picks in setup, in the Found card and in Settings.

An item is found once EG Bar has seen it on this computer (a key file, an installed tool, data from it). What shows:
- the owner's choice (config `show`) when there is one;
- otherwise found items show (while the Found card asks about them) and items never found stay out of sight.

Fixed items are below. The rest are made from what EG Bar finds, each with a key prefix:
- `cli:<program>`   a harness command-line tool (egbar.harnesses: the known ones and the owner's own)
- `provider:<id>`   a model provider seen in the proxy's usage log (Settings > Providers adds limits and names)
- `balance:<kind>`  a paid balance read from the provider (DeepSeek, Moonshot, OpenRouter)
- `server:<kind>@<host:port>`  a model server (LiteLLM, Ollama, LM Studio, llama.cpp, vLLM, any OpenAI-style)
Nothing about one person's setup is built in: every provider, model, server and balance comes from what is found
or what Settings names."""

from __future__ import annotations

import re
from dataclasses import dataclass

SECTIONS = {
    "proxies": "Models",
    "usage": "Usage",
    "harnesses": "Harnesses",
    "forge": "Home server",  # the screens use the name set in Settings
    "this_computer": "This computer",
    "events": "Recent events",
}


@dataclass(frozen=True)
class Item:
    key: str
    name: str
    section: str
    about: str = ""


ITEMS: tuple[Item, ...] = (
    Item("proxy", "AI proxy on the home server", "proxies", "Routes to the proxy on your home server, refused calls"),
    Item("local_models", "Local models on the home server", "proxies", "The local model server on your home server"),
    Item("claude_plan", "Claude plan", "usage", "5-hour and weekly use, from the Claude Code status line"),
    Item("free_models", "Calls per model", "usage", "Calls today per model through the proxy, tokens today"),
    Item("claude_code", "Claude Code", "harnesses", "Open sessions, busy or idle"),
    Item("claude_app", "Claude app", "harnesses", "The Claude desktop app: open or not"),
    Item("opencode", "OpenCode", "harnesses", "The service or desktop app, its sessions and use today"),
    Item("agent_deck", "Agent Deck", "harnesses", "Sessions running or waiting"),
    Item("forge", "Home server", "forge", "Server health, backups, disk and memory, its alerts"),
    Item("tailscale", "Tailscale", "this_computer", "On or off on this computer"),
    Item("events", "Recent events", "events", "Problems starting and clearing"),
)
BY_KEY = {i.key: i for i in ITEMS}

PROGRAM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
PROVIDER_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SERVER_ID = re.compile(r"^[a-z]+@[A-Za-z0-9.\-\[\]:]{1,120}$")
CLI_PREFIX = "cli:"
PROVIDER_PREFIX = "provider:"
BALANCE_PREFIX = "balance:"
SERVER_PREFIX = "server:"
PREFIXES = {  # prefix -> (section, pattern its rest must match)
    CLI_PREFIX: ("harnesses", PROGRAM),
    PROVIDER_PREFIX: ("usage", PROVIDER_ID),
    BALANCE_PREFIX: ("usage", PROVIDER_ID),
    SERVER_PREFIX: ("proxies", SERVER_ID),
}


def cli_key(program: str) -> str:
    return f"{CLI_PREFIX}{program}"


def provider_key(pid: str) -> str:
    return f"{PROVIDER_PREFIX}{pid}"


def balance_key(kind: str) -> str:
    return f"{BALANCE_PREFIX}{kind}"


def server_key(kind: str, addr: str) -> str:
    return f"{SERVER_PREFIX}{kind}@{addr}"


def is_cli(key: str) -> bool:
    return key.startswith(CLI_PREFIX)


def is_known(key: object) -> bool:
    """A key the config may hold: a fixed item, or a made one whose rest is well formed."""
    if not isinstance(key, str):
        return False
    if key in BY_KEY:
        return True
    for prefix, (_, pattern) in PREFIXES.items():
        if key.startswith(prefix):
            return bool(pattern.match(key[len(prefix) :]))
    return False


def section_of(key: str) -> str:
    if key in BY_KEY:
        return BY_KEY[key].section
    for prefix, (section, _) in PREFIXES.items():
        if key.startswith(prefix):
            return section
    return ""
