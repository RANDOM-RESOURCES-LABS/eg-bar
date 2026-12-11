"""The home server's AI proxy on its three routes: ssh tunnel, home network, Tailscale. The first route up is the one
the tools use."""

from __future__ import annotations

from egbar.model import SourceResult
from egbar.sources import Context
from egbar.sources.http import probe_all

TIMEOUT = 3.0


def routes(ctx: Context, port: int = 4000, tunnel: str | None = None) -> list[tuple[str, str]]:
    """The routes that are set up in Settings (none on a fresh install)."""
    f = ctx.config.forge
    tunnel = f.proxy_tunnel if tunnel is None else tunnel
    out = []
    if tunnel:
        out.append(("tunnel", tunnel))
    if f.lan_ip:
        out.append(("home network", f"{f.lan_ip}:{port}"))
    if f.tailscale_ip:
        out.append(("Tailscale", f"{f.tailscale_ip}:{port}"))
    return out


def check(ctx: Context) -> SourceResult:
    res = probe_all(routes(ctx), "/health/liveliness", TIMEOUT)
    using = next((r["name"] for r in res if r["up"]), None)
    return SourceResult("proxy_routes", ok=True, data={"routes": res, "using": using})
