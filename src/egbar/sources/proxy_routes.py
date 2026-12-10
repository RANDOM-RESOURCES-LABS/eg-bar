"""The EG-FORGE AI proxy on its three routes: ssh tunnel, home network, Tailscale. The first route up is the one
the tools use."""

from __future__ import annotations

from egbar.model import SourceResult
from egbar.sources import Context
from egbar.sources.http import probe_all

TIMEOUT = 3.0


def routes(ctx: Context) -> list[tuple[str, str]]:
    f = ctx.config.forge
    return [("tunnel", f.proxy_tunnel), ("home network", f"{f.lan_ip}:4000"), ("Tailscale", f"{f.tailscale_ip}:4000")]


def check(ctx: Context) -> SourceResult:
    res = probe_all(routes(ctx), "/health/liveliness", TIMEOUT)
    using = next((r["name"] for r in res if r["up"]), None)
    return SourceResult("proxy_routes", ok=True, data={"routes": res, "using": using})
