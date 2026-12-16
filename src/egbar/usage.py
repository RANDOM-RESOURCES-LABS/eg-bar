"""Calls through the AI proxy, from its usage log: per model, per provider, today and this month.

A row: ts, alias, model, provider, ok, in, out, error, ms, rl_req, rl_tok, cache. The provider is the row's own
`provider` field (LiteLLM writes it), unless a provider in Settings claims the row by a model or alias fragment
(`match`), which also covers older rows without the field. A row nobody claims counts as "other". Names shown come
from Settings (`model_names`, provider names), else from the ids themselves: no model or provider is built in."""

from __future__ import annotations

import time
from collections import Counter
from typing import Any

from egbar.config import Config, Provider

OTHER = "other"
LITELLM_NAMES = {  # LiteLLM's own provider ids -> the provider's usual name (vocabulary, not anyone's setup)
    "anthropic": "Anthropic",
    "azure": "Azure OpenAI",
    "azure_ai": "Azure AI",
    "bedrock": "AWS Bedrock",
    "cerebras": "Cerebras",
    "cloudflare": "Cloudflare",
    "cohere": "Cohere",
    "cohere_chat": "Cohere",
    "dashscope": "Qwen (DashScope)",
    "deepinfra": "DeepInfra",
    "deepseek": "DeepSeek",
    "fireworks_ai": "Fireworks AI",
    "gemini": "Gemini",
    "github": "GitHub Models",
    "groq": "Groq",
    "hosted_vllm": "vLLM",
    "huggingface": "Hugging Face",
    "lm_studio": "LM Studio",
    "llamafile": "llamafile",
    "mistral": "Mistral",
    "moonshot": "Moonshot",
    "nebius": "Nebius",
    "nvidia_nim": "NVIDIA NIM",
    "ollama": "Ollama",
    "ollama_chat": "Ollama",
    "openai": "OpenAI",
    "openrouter": "OpenRouter",
    "perplexity": "Perplexity",
    "sambanova": "SambaNova",
    "together_ai": "Together AI",
    "vertex_ai": "Vertex AI",
    "xai": "xAI",
    "zai": "Z.ai",
    OTHER: "Other",
}


def providers_by_id(cfg: Config) -> dict[str, Provider]:
    return {p.id: p for p in cfg.providers}


def provider_name(pid: str, cfg: Config) -> str:
    p = providers_by_id(cfg).get(pid)
    if p and p.name:
        return p.name
    return LITELLM_NAMES.get(pid) or pid.replace("_", " ").replace("-", " ").title()


def provider_short(pid: str, cfg: Config) -> str:
    p = providers_by_id(cfg).get(pid)
    return (p.short if p and p.short else "") or provider_name(pid, cfg)


def provider_of(r: dict[str, Any], cfg: Config) -> str | None:
    """The provider a row counts for; None for a request the proxy refused before any model ran."""
    model = str(r.get("model") or "")
    if not model:
        return None
    alias = str(r.get("alias") or "")
    for p in cfg.providers:
        if any(frag and (frag in model or (alias and frag in alias)) for frag in p.match):
            return p.id
    field = r.get("provider")
    return str(field) if field else OTHER


def model_name(r: dict[str, Any], cfg: Config) -> str:
    m = str(r.get("model") or "")
    if not m:
        return "Unknown model"
    for frag in sorted(cfg.model_names, key=len, reverse=True):
        if frag in m:
            return cfg.model_names[frag]
    return m.rstrip("/").split("/")[-1] or m


def is_busy(r: dict[str, Any]) -> bool:
    """Refused for a rate limit: the next model in the chain answered."""
    e = str(r.get("error"))
    return "429" in e or "RateLimitError" in e


def day_start(now: float) -> float:
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))


def month_start(now: float) -> float:
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, 1, 0, 0, 0, 0, 0, -1))


def month_counts(rows: list[dict[str, Any]], now: float, cfg: Config) -> Counter[str]:
    """Calls this month per provider (answered from cache does not count: the provider never saw it)."""
    m0 = month_start(now)
    out: Counter[str] = Counter()
    for r in rows:
        if r.get("ts", 0) >= m0 and not r.get("cache"):
            p = provider_of(r, cfg)
            if p:
                out[p] += 1
    return out


def server_month(counts: Any, cfg: Config) -> Counter[str] | None:
    """The home server's month counts ("provider<TAB>model<TAB>alias" -> calls), counted with Settings' rules."""
    if not isinstance(counts, dict):
        return None
    out: Counter[str] = Counter()
    for key, n in counts.items():
        if not isinstance(key, str) or not isinstance(n, int) or isinstance(n, bool) or n < 0:
            continue
        prov, _, rest = key.partition("\t")
        model, _, alias = rest.partition("\t")
        p = provider_of({"provider": prov, "model": model, "alias": alias}, cfg)
        if p:
            out[p] += n
    return out


def summary(rows: list[dict[str, Any]], now: float, cfg: Config) -> dict[str, Any]:
    """Today's calls through the proxy: per model, per provider, refused and failed calls, tokens."""
    t0 = day_start(now)
    rows = sorted((r for r in rows if r["ts"] >= t0), key=lambda r: r["ts"])
    refused = [r for r in rows if not r.get("model")]
    rows = [r for r in rows if r.get("model")]
    cached = [r for r in rows if r.get("cache")]
    rows = [r for r in rows if not r.get("cache")]
    per: dict[str, dict[str, Any]] = {}
    prov: dict[str, dict[str, Any]] = {}
    for r in rows:
        pid = provider_of(r, cfg) or OTHER
        busy = is_busy(r)
        d = per.setdefault(
            model_name(r, cfg),
            {"n": 0, "ok": 0, "busy": 0, "ms": [], "last": 0, "in": 0, "out": 0, "hour": 0, "hour_ok": 0, "busy_5m": 0},
        )
        d["n"] += 1
        d["ok"] += bool(r.get("ok"))
        d["busy"] += busy
        d["last"] = r["ts"]
        d["in"] += int(r.get("in") or 0)
        d["out"] += int(r.get("out") or 0)
        if r["ts"] > now - 3600:
            d["hour"] += 1
            d["hour_ok"] += bool(r.get("ok"))
        if busy and r["ts"] > now - 300:
            d["busy_5m"] += 1
        if r.get("ok") and r.get("ms"):
            d["ms"].append(r["ms"])
        p = prov.setdefault(
            pid, {"n": 0, "min": 0, "busy_today": 0, "busy_5m": 0, "fails": 0, "left": None, "tok": None}
        )
        p["n"] += 1
        p["min"] += r["ts"] > now - 60
        p["busy_today"] += busy
        p["busy_5m"] += busy and r["ts"] > now - 300
        p["fails"] += not r.get("ok") and not busy
        if r.get("rl_req") is not None:  # the newest rate-limit headers win (rows are in time order)
            p["left"], p["tok"] = r.get("rl_req"), r.get("rl_tok")
    return {
        "per": sorted(per.items(), key=lambda kv: -kv[1]["n"]),
        "providers": dict(sorted(prov.items(), key=lambda kv: -kv[1]["n"])),
        "total": len(rows),
        "refused": len(refused),
        "refused_last": refused[-1]["ts"] if refused else None,
        "other_fails": sum(not r.get("ok") and not is_busy(r) for r in rows),
        "tok_in": sum(int(r.get("in") or 0) for r in rows),
        "tok_out": sum(int(r.get("out") or 0) for r in rows),
        "cache_hits": len(cached),
        "best": best_model(per),
    }


def best_model(per: dict[str, dict[str, Any]]) -> tuple[str, str] | None:
    """The model answering best in the last hour and not refused as busy in the last 5 minutes: (name, why)."""
    ranked = []
    for name, d in per.items():
        if d["hour"] == 0 or d["busy_5m"]:
            continue
        ranked.append((d["hour_ok"] / d["hour"], d["hour"], name))
    if not ranked:
        return None
    ratio, n, name = max(ranked)
    if ratio == 0:
        return None
    return name, f"{round(100 * ratio)}% answered of {n} call{'s' if n != 1 else ''} in the last hour, no recent limits"
