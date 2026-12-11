"""The home server's local model server (the router's web page answers /login) on tunnel, home network and Tailscale."""

from __future__ import annotations

from egbar.model import SourceResult
from egbar.sources import Context
from egbar.sources.http import probe_all
from egbar.sources.proxy_routes import routes

TIMEOUT = 3.0


def check(ctx: Context) -> SourceResult:
    res = probe_all(routes(ctx, 8080, ctx.config.forge.models_tunnel), "/login", TIMEOUT)
    using = next((r["name"] for r in res if r["up"]), None)
    return SourceResult("local_models", ok=True, data={"routes": res, "using": using})
