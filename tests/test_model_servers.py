"""Model servers: each kind told apart by how it answers, other programs on the same port never taken for one, keys
only in the header, and the lines the panel shows."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path

import httpx
import pytest

from egbar import rules
from egbar.config import Config, Server
from egbar.sources import Context, model_servers
from egbar.state import State
from tests.conftest import healthy_results, ok

REAL_CLIENT = httpx.Client
KEY = "sk-server-key-0123456789"

Handler = Callable[[httpx.Request], httpx.Response]

ANSWERS: dict[str, dict[str, httpx.Response]] = {
    "ollama": {
        "/": httpx.Response(200, text="Ollama is running"),
        "/api/version": httpx.Response(200, json={"version": "0.13.1"}),
        "/api/tags": httpx.Response(200, json={"models": [{"name": "qwen3:8b"}, {"name": "gemma3:4b"}]}),
        "/api/ps": httpx.Response(200, json={"models": [{"name": "qwen3:8b"}]}),
    },
    "lmstudio": {
        "/api/v1/models": httpx.Response(
            200,
            json={
                "models": [
                    {"key": "qwen3-8b", "display_name": "Qwen3 8B", "loaded_instances": [{"id": "x"}]},
                    {"key": "phi-4", "display_name": "Phi 4", "loaded_instances": []},
                ]
            },
        )
    },
    "litellm": {
        "/health/liveliness": httpx.Response(200, text='"I\'m alive!"'),
        "/v1/models": httpx.Response(200, json={"data": [{"id": "a"}, {"id": "b"}, {"id": "c"}]}),
    },
    "llamacpp": {
        "/props": httpx.Response(200, json={"build_info": "b6000", "default_generation_settings": {}}),
        "/health": httpx.Response(200, json={"status": "ok"}),
        "/v1/models": httpx.Response(200, json={"data": [{"id": "model.gguf"}]}),
    },
    "vllm": {
        "/version": httpx.Response(200, json={"version": "0.11.0"}),
        "/v1/models": httpx.Response(200, json={"data": [{"id": "Qwen/Qwen3-8B"}]}),
    },
    "openai": {"/v1/models": httpx.Response(200, json={"object": "list", "data": [{"id": "m1"}, {"id": "m2"}]})},
}


def serve(routes: dict[str, httpx.Response], seen: list[httpx.Request] | None = None) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        assert request.method == "GET"  # only reads, never changes anything on a server
        return routes.get(request.url.path, httpx.Response(404, text="Not Found"))

    return handler


def mock(monkeypatch: pytest.MonkeyPatch, handler: Handler) -> None:
    monkeypatch.setattr(
        model_servers.httpx, "Client", lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(handler), **kw)
    )


@pytest.mark.parametrize(
    ("kind", "models", "loaded", "version"),
    [
        ("ollama", 2, ["qwen3:8b"], "0.13.1"),
        ("lmstudio", 2, ["Qwen3 8B"], ""),
        ("litellm", 3, [], ""),
        ("llamacpp", 1, ["model.gguf"], "b6000"),
        ("vllm", 1, ["Qwen/Qwen3-8B"], "0.11.0"),
        ("openai", 2, [], ""),
    ],
)
def test_find_out_tells_each_kind_apart(
    monkeypatch: pytest.MonkeyPatch, kind: str, models: int, loaded: list[str], version: str
) -> None:
    mock(monkeypatch, serve(ANSWERS[kind]))
    s = model_servers.probe("http://192.168.1.9:9000", "auto", None, named=True)
    assert s["up"] and s["kind"] == kind and s["error"] == ""
    assert s["models"] == models and s["loaded"] == loaded and s["version"] == version
    assert s["addr"] == "192.168.1.9:9000"


def test_another_program_on_the_port_is_not_a_model_server(ctx: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    mock(monkeypatch, lambda request: httpx.Response(200, text="<html>a web app</html>"))
    ctx.config.scan_local = True
    assert model_servers.check(ctx).data["servers"] == []  # scanned here: left out
    ctx.config.servers = [Server("Box", "http://192.168.1.9:9000")]
    (s,) = model_servers.check(ctx).data["servers"]  # named in Settings: shown with why
    assert not s["up"] and s["error"] == "answers, but not like a model server" and s["name"] == "Box"
    s = model_servers.probe("http://192.168.1.9:9000", "ollama", None)
    assert s["error"] == "answers, but not like Ollama"


def test_down_and_slow_are_plain(monkeypatch: pytest.MonkeyPatch) -> None:
    def refused(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    def slow(request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    mock(monkeypatch, refused)
    assert model_servers.probe("http://127.0.0.1:11434", "auto", None)["error"] == "not running (connection refused)"
    mock(monkeypatch, slow)
    assert model_servers.probe("http://127.0.0.1:11434", "ollama", None)["error"].startswith("no answer in")


def test_scan_looks_at_the_usual_ports_and_skips_ones_named(ctx: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.port == 11434:
            return serve(ANSWERS["ollama"])(request)
        raise httpx.ConnectError("refused")

    mock(monkeypatch, handler)
    ctx.config.scan_local = True
    ctx.config.servers = [Server("Mine", "http://localhost:1234", "lmstudio")]
    servers = model_servers.check(ctx).data["servers"]
    assert [(s["name"], s["up"]) for s in servers] == [("Mine", False), ("Ollama", True)]
    ports = {r.url.port for r in seen if r.url.host == "127.0.0.1"}
    assert ports == {4000, 11434, 8080, 8000}  # 1234 is the named one, asked at its own address only
    ctx.config.scan_local = False
    ctx.config.servers = []
    assert model_servers.check(ctx).data["servers"] == []


def test_key_goes_only_in_the_header(home: Path, ctx: Context, monkeypatch: pytest.MonkeyPatch) -> None:
    key_file = home / "srv.key"
    key_file.write_text(KEY + "\n", "utf-8")
    seen: list[httpx.Request] = []
    mock(monkeypatch, serve(ANSWERS["vllm"], seen))
    ctx.config.scan_local = False
    ctx.config.servers = [Server("GPU box", "http://10.0.0.5:8000", "vllm", str(key_file))]
    (s,) = model_servers.check(ctx).data["servers"]
    assert s["up"] and all(r.headers["authorization"] == f"Bearer {KEY}" for r in seen)
    assert all(KEY not in str(r.url) for r in seen) and KEY not in repr(s)
    mock(monkeypatch, lambda request: httpx.Response(401, json={"error": "no key"}))
    s = model_servers.probe("http://10.0.0.5:8000", "openai", None)
    assert s["up"] and s["note"] == "needs its key to list models"


def server_row(**over: object) -> dict[str, object]:
    row: dict[str, object] = {
        "kind": "ollama",
        "name": "Ollama",
        "url": "http://127.0.0.1:11434",
        "addr": "127.0.0.1:11434",
        "named": False,
        "up": True,
        "ms": 4,
        "error": "",
        "version": "0.13.1",
        "models": 5,
        "loaded": ["a", "b", "c", "d"],
        "note": "",
    }
    row.update(over)
    return row


def test_panel_lines_for_servers_up_down_and_gone() -> None:
    state, cfg = State(), Config()
    r = healthy_results()
    r["model_servers"] = ok("model_servers", servers=[server_row()])
    s = rules.build(r, state, cfg, now=time.time())
    text = [ln.text for sec in s.sections for ln in sec.lines]
    assert "Ollama (127.0.0.1:11434): up · 5 models · loaded: a, b, c +1" in text
    assert any(i.key == "server:ollama@127.0.0.1:11434" and i.found for i in s.items)
    r["model_servers"] = ok("model_servers", servers=[])  # stopped since
    text = [ln.text for sec in rules.build(r, state, cfg).sections for ln in sec.lines]
    assert "Ollama (127.0.0.1:11434): not running" in text
    named = server_row(named=True, up=False, error="not running (connection refused)", addr="10.0.0.5:11434")
    r["model_servers"] = ok("model_servers", servers=[named])
    lines = [ln for sec in rules.build(r, state, cfg).sections for ln in sec.lines]
    down = next(ln for ln in lines if ln.text.startswith("Ollama (10.0.0.5:11434)"))
    assert down.level == "warn" and "connection refused" in down.text
