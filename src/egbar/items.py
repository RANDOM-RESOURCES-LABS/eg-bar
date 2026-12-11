"""Everything EG Bar can show, one switch each: what the owner picks in setup, in the Found card and in Settings.

An item is found once EG Bar has seen it on this computer (a key file, an installed tool, data from it). What shows:
- the owner's choice (config `show`) when there is one;
- otherwise found items show (while the Found card asks about them) and items never found stay out of sight.
Harness command-line tools are items too: a built-in list of known ones plus the owner's own (Settings)."""

from __future__ import annotations

import re
from dataclasses import dataclass

SECTIONS = {
    "proxies": "Proxies",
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
    Item("proxy", "AI proxy", "proxies", "Routes to the AI proxy, the best model now, refused calls, tokens today"),
    Item("local_models", "Local models", "proxies", "The local model server on your home server"),
    Item("claude_plan", "Claude plan", "usage", "5-hour and weekly use, from the Claude Code status line"),
    Item("free_models", "Free models", "usage", "Calls today per model through the proxy"),
    Item("nvidia", "NVIDIA", "usage", "Calls this minute against the free cap"),
    Item("groq", "Groq", "usage", "Requests left today"),
    Item("cerebras", "Cerebras", "usage", "Requests left today"),
    Item("gemini", "Gemini", "usage", "Calls today"),
    Item("cohere", "Cohere", "usage", "Calls this month on the trial key"),
    Item("cloudflare", "Cloudflare", "usage", "Embedding calls today"),
    Item("deepseek", "DeepSeek balance", "usage", "Balance and spend today"),
    Item("claude_code", "Claude Code", "harnesses", "Open sessions, busy or idle"),
    Item("opencode", "OpenCode", "harnesses", "The service, its sessions and use today"),
    Item("agent_deck", "Agent Deck", "harnesses", "Sessions running or waiting"),
    Item("forge", "Home server", "forge", "Server health, backups, disk and memory, its alerts"),
    Item("tailscale", "Tailscale", "this_computer", "On or off on this computer"),
    Item("events", "Recent events", "events", "Problems starting and clearing"),
)
BY_KEY = {i.key: i for i in ITEMS}

# Harness command-line tools EG Bar knows by their program name. Shown only once found on this computer.
KNOWN_CLIS: tuple[tuple[str, str], ...] = (
    ("codex", "Codex CLI"),
    ("gemini", "Gemini CLI"),
    ("aider", "Aider"),
    ("goose", "Goose"),
    ("cursor-agent", "Cursor Agent"),
    ("qwen", "Qwen Code"),
    ("crush", "Crush"),
    ("amp", "Amp"),
    ("copilot", "Copilot CLI"),
    ("kimi", "Kimi CLI"),
)
PROGRAM = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
CLI_PREFIX = "cli:"


def cli_key(program: str) -> str:
    return f"{CLI_PREFIX}{program}"


def is_cli(key: str) -> bool:
    return key.startswith(CLI_PREFIX)


def section_of(key: str) -> str:
    return "harnesses" if is_cli(key) else BY_KEY[key].section if key in BY_KEY else ""
