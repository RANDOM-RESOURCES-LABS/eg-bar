"""Usage log parsing and the per-model counts (port of the old free_models)."""

from __future__ import annotations

import json
import time

from egbar import usage
from egbar.config import Config, Provider
from egbar.sources import usage_log
from egbar.sources.usage_log import parse_rows

NOW = time.mktime((2026, 12, 10, 15, 0, 0, 0, 0, -1))
YESTERDAY = NOW - 86400


def row(**kw: object) -> dict[str, object]:
    r: dict[str, object] = {
        "ts": NOW - 30,
        "model": "nvidia/nemotron-3.5-super-x",
        "provider": "nvidia_nim",
        "ok": True,
        "in": 100,
        "out": 10,
    }
    r.update(kw)
    return r


def test_parse_rows_skips_bad_lines_and_bad_numbers() -> None:
    text = "\n".join(
        [
            json.dumps(row()),
            "not json",
            json.dumps([1, 2]),
            json.dumps({"model": "x"}),  # no ts
            json.dumps(row(ts=True)),  # bool is not a time
            json.dumps(row(**{"in": "lots"})),
            "",
        ]
    )
    rows = parse_rows(text)
    assert len(rows) == 2
    assert rows[1]["in"] is None


def test_counts_today_only_with_busy_cache_and_refused() -> None:
    rows = [
        row(),
        row(ts=YESTERDAY),  # yesterday: not counted
        row(ok=False, error="litellm.RateLimitError: 429"),  # NVIDIA busy, another model answered
        row(cache=True),  # answered from the proxy cache
        {"ts": NOW - 10, "model": None, "ok": False, "error": "auth"},  # refused before a model ran
        row(model="openai/gpt-oss-120b", provider="groq", rl_req=900, rl_tok=5000),
        row(model="gpt-oss-120b", provider="cerebras", rl_req=2399, rl_tok=99999),
        row(model="gemini-3.5-flash-lite", provider="gemini", ok=False, error="500"),
        row(model="@cf/baai/bge-m3", provider=None),  # an older row without the field
        row(ts=NOW - 5, ms=1500),
    ]
    cfg = Config()
    cfg.model_names = {"nemotron-3.5-super": "Nemotron 3.5 Super"}
    fm = usage.summary(rows, NOW, cfg)
    names = dict(fm["per"])
    assert names["Nemotron 3.5 Super"]["n"] == 3
    assert names["Nemotron 3.5 Super"]["busy"] == 1
    assert names["gpt-oss-120b"]["n"] == 2  # no names in Settings: the id's last part, both providers together
    assert fm["refused"] == 1 and fm["cache_hits"] == 1
    assert fm["other_fails"] == 1  # the Gemini 500, not the 429
    assert fm["total"] == 7  # today, answered by a model, not from cache
    prov = fm["providers"]
    assert prov["nvidia_nim"]["n"] == 3 and prov["nvidia_nim"]["busy_today"] == 1
    assert prov["groq"]["left"] == 900 and prov["cerebras"]["left"] == 2399
    assert prov["gemini"]["fails"] == 1 and prov["other"]["n"] == 1  # the row without a provider field


def test_provider_from_the_row_or_claimed_by_settings() -> None:
    cfg = Config()
    assert usage.provider_of({"model": "x", "provider": "gemini"}, cfg) == "gemini"
    assert usage.provider_of({"model": "nvidia/whatever"}, cfg) == "other"  # nothing built in
    assert usage.provider_of({"model": None}, cfg) is None  # refused before a model ran
    cfg.providers = [Provider("cloudflare", match=["@cf/"]), Provider("cerebras", match=["cheap-first"])]
    assert usage.provider_of({"model": "@cf/baai/bge-m3"}, cfg) == "cloudflare"
    assert usage.provider_of({"model": "gpt-oss-120b", "alias": "cheap-first", "provider": "groq"}, cfg) == "cerebras"
    assert usage.provider_name("nvidia_nim", cfg) == "NVIDIA NIM" and usage.provider_name("my_box", cfg) == "My Box"
    month = usage.server_month({"cohere\trerank-v5\tcohere-rerank": 5, "bad": True, "x\ty\tz": -1}, cfg)
    assert month == {"cohere": 5}


def test_local_log_source(home) -> None:
    s = usage_log.check(None)  # type: ignore[arg-type]
    assert s.ok and s.data == {"rows": [], "present": False}
    p = home / ".litellm" / "usage.jsonl"
    p.parent.mkdir()
    p.write_text(json.dumps(row()) + "\n", encoding="utf-8")
    s = usage_log.check(None)  # type: ignore[arg-type]
    assert s.ok and len(s.data["rows"]) == 1
