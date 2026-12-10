"""Health probes over HTTP: several addresses at once, each with its own timeout and latency."""

from __future__ import annotations

import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx


def probe(url: str, timeout: float) -> dict[str, Any]:
    """One GET. Returns {"up", "ms", "error"}; any non-200 answer counts as down with its reason."""
    t0 = time.monotonic()
    try:
        with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False) as c:
            r = c.get(url)
    except httpx.TimeoutException:
        return {"up": False, "ms": None, "error": f"no answer in {timeout:g} s"}
    except httpx.ConnectError:
        return {"up": False, "ms": None, "error": "connection refused or no route"}
    except httpx.HTTPError as e:
        return {"up": False, "ms": None, "error": f"network error ({type(e).__name__})"}
    ms = round((time.monotonic() - t0) * 1000)
    if r.status_code != 200:
        return {"up": False, "ms": ms, "error": f"answered {r.status_code}"}
    return {"up": True, "ms": ms, "error": ""}


def probe_all(routes: list[tuple[str, str]], path: str, timeout: float) -> list[dict[str, Any]]:
    """routes = [(name, "host:port"), ...] probed in parallel; results keep the input order."""
    with ThreadPoolExecutor(max_workers=max(1, len(routes))) as pool:
        futures = [pool.submit(probe, f"http://{addr}{path}", timeout) for _, addr in routes]
        return [{"name": name, "addr": addr, **f.result()} for (name, addr), f in zip(routes, futures, strict=True)]
