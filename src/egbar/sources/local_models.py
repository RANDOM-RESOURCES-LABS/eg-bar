"""EG-FORGE's local model server (the router's web page answers /login) on tunnel, home network and Tailscale."""

from __future__ import annotations

from egbar.model import SourceResult
from egbar.sources import Context
from egbar.sources.http import probe_all

TIMEOUT = 3.0


def check(ctx: Context) -> SourceResult:
    f = ctx.config.forge
    res = probe_all(
        [("tunnel", f.models_tunnel), ("home network", f"{f.lan_ip}:8080"), ("Tailscale", f"{f.tailscale_ip}:8080")],
        "/login",
        TIMEOUT,
    )
    using = next((r["name"] for r in res if r["up"]), None)
    return SourceResult("local_models", ok=True, data={"routes": res, "using": using})
