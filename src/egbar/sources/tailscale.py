"""Tailscale on this computer: on when an interface holds a 100.64.0.0/10 address (works on every OS without
asking the Tailscale CLI); 'not installed' when there is no address and no tailscale tool."""

from __future__ import annotations

import ipaddress
import socket

import psutil

from egbar import procs
from egbar.model import SourceResult
from egbar.sources import Context

CGNAT = ipaddress.ip_network("100.64.0.0/10")


def tailscale_address() -> str | None:
    for addrs in psutil.net_if_addrs().values():
        for a in addrs:
            if a.family == socket.AF_INET:
                try:
                    if ipaddress.ip_address(a.address) in CGNAT:
                        return a.address
                except ValueError:
                    continue
    return None


def check(ctx: Context) -> SourceResult:
    try:
        addr = tailscale_address()
    except OSError:
        return SourceResult.fail("tailscale", "network interfaces could not be read")
    if addr:
        return SourceResult("tailscale", ok=True, data={"state": "on", "address": addr})
    installed = procs.find_tool("tailscale") is not None
    return SourceResult("tailscale", ok=True, data={"state": "off" if installed else "not installed"})
