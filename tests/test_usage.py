"""Usage log parsing and the per-model counts (port of the old free_models)."""

from __future__ import annotations

import json
import time

from egbar import rules
from egbar.sources import usage_log
from egbar.sources.usage_log import parse_rows

NOW = time.mktime((2026, 12, 10, 15, 0, 0, 0, 0, -1))
YESTERDAY = NOW - 86400


def row(**kw: object) -> dict[str, object]:
    r: dict[str, object] = {"ts": NOW - 30, "model": "nvidia/nemotron-3.5-super-x", "ok": True, "in": 100, "out": 10}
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
        row(model="openai/gpt-oss-120b", rl_req=900, rl_tok=5000),
        row(model="gpt-oss-120b", rl_req=2399, rl_tok=99999),
        row(model="gemini-3.5-flash-lite", ok=False, error="500"),
        row(model="@cf/baai/bge-m3"),
        row(ts=NOW - 5, ms=1500),
    ]
    fm = rules.free_models(rows, NOW)
    names = dict(fm["per"])
    assert names["Nemotron 3.5 Super"]["n"] == 3
    assert names["Nemotron 3.5 Super"]["busy"] == 1
    assert names["Groq gpt-oss-120b"]["n"] == 1
    assert names["Cerebras gpt-oss-120b"]["n"] == 1
    assert fm["nv_today"] == 3 and fm["nv_busy_5m"] == 1
    assert fm["groq_left"] == 900 and fm["cb_left"] == 2399
    assert fm["gemini_busy"] == 1 and fm["cf_today"] == 1
    assert fm["refused"] == 1 and fm["cache_hits"] == 1
    assert fm["other_fails"] == 1  # the Gemini 500, not the 429


def test_provider_from_old_rows_without_provider_field() -> None:
    assert rules.provider({"model": "cheap-first"}) == "cerebras"
    assert rules.provider({"model": "openai/gpt-oss-120b"}) == "groq"
    assert rules.provider({"model": "rerank-v5"}) == "cohere"
    assert rules.provider({"model": "nvidia/whatever"}) == "nvidia_nim"
    assert rules.provider({"model": "x", "provider": "gemini"}) == "gemini"
    assert rules.provider({"model": None}) is None


def test_local_log_source(home) -> None:
    s = usage_log.check(None)  # type: ignore[arg-type]
    assert s.ok and s.data == {"rows": [], "present": False}
    p = home / ".litellm" / "usage.jsonl"
    p.parent.mkdir()
    p.write_text(json.dumps(row()) + "\n", encoding="utf-8")
    s = usage_log.check(None)  # type: ignore[arg-type]
    assert s.ok and len(s.data["rows"]) == 1
