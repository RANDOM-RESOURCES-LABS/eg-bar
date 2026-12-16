"""Model servers: LiteLLM, Ollama, LM Studio, llama.cpp, vLLM or any OpenAI-style server.

On this computer each is looked for at its usual port (`scan_local`); one counts as found only when it answers the
way that server does, so another program on the same port is never mistaken for it. Servers named in Settings are
checked at their address; their kind may be left to "Find out". Only GET requests that read are sent. A key (for a
server that wants one to list its models) is read in this process and sent only in the request header."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from egbar import secrets
from egbar.config import SERVER_KINDS, Server
from egbar.model import SourceResult
from egbar.sources import Context, arr, obj

TIMEOUT = 2.5
LOCAL = (  # kind, usual port on this computer
    ("litellm", 4000),
    ("ollama", 11434),
    ("lmstudio", 1234),
    ("llamacpp", 8080),
    ("vllm", 8000),
)
AUTO_ORDER = ("ollama", "lmstudio", "litellm", "llamacpp", "vllm", "openai")


class Http:
    """GETs against one server; answers are (status, json or None, text)."""

    def __init__(self, base: str, key: str | None) -> None:
        self.base = base.rstrip("/")
        self.headers = {"Accept": "application/json"}
        if key:
            self.headers["Authorization"] = f"Bearer {key}"
        self.client = httpx.Client(timeout=TIMEOUT, follow_redirects=False, trust_env=False)

    def get(self, path: str) -> tuple[int, Any, str]:
        r = self.client.get(self.base + path, headers=self.headers)
        try:
            body: Any = r.json()
        except ValueError:
            body = None
        return r.status_code, body, r.text[:2000]

    def close(self) -> None:
        self.client.close()


def _ids(body: Any) -> list[str]:
    return [str(m["id"]) for m in arr(obj(body).get("data")) if isinstance(m, dict) and m.get("id")]


def _openai_models(h: Http) -> dict[str, Any]:
    code, body, _ = h.get("/v1/models")
    if code in (401, 403):
        return {"models": None, "loaded": [], "note": "needs its key to list models"}
    if code == 200 and isinstance(obj(body).get("data"), list):
        ids = _ids(body)
        return {"models": len(ids), "loaded": [], "note": ""}
    return {"models": None, "loaded": [], "note": ""}


# Each reader returns the server's facts when it is that kind of server, else None.
def read_ollama(h: Http) -> dict[str, Any] | None:
    code, _, text = h.get("/")
    if code != 200 or "ollama is running" not in text.lower():
        return None
    _, ver, _ = h.get("/api/version")
    _, tags, _ = h.get("/api/tags")
    _, ps, _ = h.get("/api/ps")
    models = [m for m in arr(obj(tags).get("models")) if isinstance(m, dict)]
    loaded = [str(m.get("name") or m.get("model")) for m in arr(obj(ps).get("models")) if isinstance(m, dict)]
    return {"version": str(obj(ver).get("version") or ""), "models": len(models), "loaded": loaded, "note": ""}


def read_lmstudio(h: Http) -> dict[str, Any] | None:
    code, body, _ = h.get("/api/v1/models")
    if code == 200 and isinstance(obj(body).get("models"), list):
        ms = [m for m in arr(obj(body).get("models")) if isinstance(m, dict)]
        loaded = [str(m.get("display_name") or m.get("key")) for m in ms if arr(m.get("loaded_instances"))]
        return {"version": "", "models": len(ms), "loaded": loaded, "note": ""}
    code, body, _ = h.get("/api/v0/models")
    data = arr(obj(body).get("data"))
    if code == 200 and data and all(isinstance(m, dict) and "state" in m for m in data):
        loaded = [str(m.get("id")) for m in data if m.get("state") == "loaded"]
        return {"version": "", "models": len(data), "loaded": loaded, "note": ""}
    return None


def read_litellm(h: Http) -> dict[str, Any] | None:
    code, _, text = h.get("/health/liveliness")
    if code != 200 or "alive" not in text.lower():
        return None
    return {"version": "", **_openai_models(h)}


def read_llamacpp(h: Http) -> dict[str, Any] | None:
    code, props, _ = h.get("/props")
    p = obj(props)
    if code != 200 or not ("default_generation_settings" in p or "build_info" in p or "model_path" in p):
        return None
    _, health, _ = h.get("/health")
    code, body, _ = h.get("/v1/models")
    ids = _ids(body) if code == 200 else []
    note = "loading its model" if obj(health).get("status") not in (None, "ok") else ""
    if code in (401, 403):
        note = "needs its key to list models"
    return {"version": str(p.get("build_info") or ""), "models": len(ids) or None, "loaded": ids, "note": note}


def read_vllm(h: Http) -> dict[str, Any] | None:
    code, ver, _ = h.get("/version")
    if code != 200 or not obj(ver).get("version"):
        return None
    _, body, _ = h.get("/v1/models")
    ids = _ids(body)
    return {"version": str(obj(ver)["version"]), "models": len(ids) or None, "loaded": ids, "note": ""}


def read_openai(h: Http) -> dict[str, Any] | None:
    code, body, _ = h.get("/v1/models")
    if code in (401, 403):
        return {"version": "", "models": None, "loaded": [], "note": "needs its key to list models"}
    if code != 200 or not isinstance(obj(body).get("data"), list):
        return None
    return {"version": "", "models": len(_ids(body)), "loaded": [], "note": ""}


READERS: dict[str, Callable[[Http], dict[str, Any] | None]] = {
    "ollama": read_ollama,
    "lmstudio": read_lmstudio,
    "litellm": read_litellm,
    "llamacpp": read_llamacpp,
    "vllm": read_vllm,
    "openai": read_openai,
}


def addr_of(url: str) -> str:
    u = urlsplit(url)
    port = u.port or (443 if u.scheme == "https" else 80)
    return f"{u.hostname}:{port}"


def probe(url: str, kind: str, key: str | None, name: str = "", named: bool = False) -> dict[str, Any]:
    """One server. kind "auto" tries each reader in turn. Down or not that kind: up False with a plain reason."""
    t0 = time.monotonic()
    h = Http(url, key)
    found: dict[str, Any] | None = None
    real = kind
    try:
        for k in AUTO_ORDER if kind == "auto" else (kind,):
            found = READERS[k](h)
            if found is not None:
                real = k
                break
    except httpx.TimeoutException:
        error = f"no answer in {TIMEOUT:g} s"
    except httpx.ConnectError:
        error = "not running (connection refused)"
    except httpx.HTTPError as e:
        error = f"network error ({type(e).__name__})"
    else:
        error = (
            ""
            if found
            else "answers, but not like a model server"
            if kind == "auto"
            else (f"answers, but not like {SERVER_KINDS[kind]}")
        )
    finally:
        h.close()
    ms = round((time.monotonic() - t0) * 1000)
    shown = name or SERVER_KINDS.get(real, real)
    out: dict[str, Any] = {
        "kind": real,
        "name": shown,
        "url": url,
        "addr": addr_of(url),
        "named": named,
        "up": found is not None,
        "ms": ms,
        "error": error,
    }
    return {**out, **(found or {"version": "", "models": None, "loaded": [], "note": ""})}


def _key(s: Server) -> str | None:
    if not s.key_file:
        return None
    try:
        return secrets.read_key_file(Path(s.key_file).expanduser())
    except secrets.KeyMissing:
        return None


def check(ctx: Context) -> SourceResult:
    jobs: list[Callable[[], dict[str, Any]]] = []
    named_addrs = set()
    for s in ctx.config.servers:
        named_addrs.add(addr_of(s.url))
        jobs.append(lambda s=s: probe(s.url, s.kind, _key(s), s.name, named=True))
    if ctx.config.scan_local:
        for kind, port in LOCAL:
            if f"127.0.0.1:{port}" in named_addrs or f"localhost:{port}" in named_addrs:
                continue
            jobs.append(lambda kind=kind, port=port: probe(f"http://127.0.0.1:{port}", kind, None))
    if not jobs:
        return SourceResult("model_servers", ok=True, data={"servers": []})
    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        results = list(pool.map(lambda f: f(), jobs))
    # a server scanned on this computer counts only when it answered as that server
    servers = [r for r in results if r["named"] or r["up"]]
    return SourceResult("model_servers", ok=True, data={"servers": servers})
