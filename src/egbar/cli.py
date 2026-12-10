"""egbar: the tray app, or one check printed: --text, --json, --snapshot out.png [--dark], --once."""

from __future__ import annotations

import argparse
import json
import sys
import time
from decimal import Decimal
from typing import Any

from egbar import __version__
from egbar.model import Status


def text(status: Status) -> str:
    out = [f"[{status.level}] {status.title}"]
    for p in status.problems:
        out.append(f"  ! {p.text}" + (f"  -> {p.fix}" if p.fix else ""))
    for s in status.sections:
        out.append(s.title)
        for line in s.lines:
            out.append(f"  {line.text}  ({line.level})")
    if status.update:
        out.append(f"Update available: {status.update.target}")
    if status.events:
        out.append("Recent events")
        for e in status.events[:10]:
            when = time.strftime("%d %b %H:%M", time.localtime(e.t))
            out.append(f"  {when} {'Fixed: ' if e.kind == 'cleared' else ''}{e.text}")
    return "\n".join(out)


def _default(o: Any) -> Any:
    if isinstance(o, Decimal):
        return str(o)
    raise TypeError(type(o).__name__)


def collect_once() -> Status:
    from egbar import config
    from egbar.collector import Collector
    from egbar.state import State

    cfg, _ = config.load()
    c = Collector(cfg, State())
    try:
        status = c.refresh(force=True)
    finally:
        c.shutdown()
    assert status is not None  # a fresh collector is never mid-refresh
    return status


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="egbar", description="EG Bar: status of the AI setup (read-only).")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--text", action="store_true", help="check once and print readable text")
    g.add_argument("--json", action="store_true", help="check once and print JSON")
    g.add_argument("--once", action="store_true", help="check once, print JSON, exit 0 (smoke test)")
    g.add_argument("--snapshot", metavar="PNG", help="draw the panel with live data to a PNG and exit")
    ap.add_argument("--dark", action="store_true", help="with --snapshot: dark appearance")
    ap.add_argument("--version", action="version", version=f"EG Bar {__version__}")
    a = ap.parse_args(argv)

    if a.text or a.json or a.once:
        try:
            status = collect_once()
        except Exception as e:  # always print something valid
            print(f"Status check failed: {type(e).__name__}", file=sys.stderr)
            return 1
        if a.text:
            print(text(status))
        else:
            json.dump(status.to_json(), sys.stdout, default=_default)
            print()
        return 0
    if a.snapshot:
        from egbar.ui.snapshot import write_snapshot

        return write_snapshot(a.snapshot, dark=a.dark, status=collect_once())
    from egbar.app import run

    return run()
