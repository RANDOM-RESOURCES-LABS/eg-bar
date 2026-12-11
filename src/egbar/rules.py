"""Turn source results into what the bar shows: problems with fixes, sections of lines, title and level.

Ported from the old EG Bar's eg_bar.py (same wording, same thresholds) plus the new Proxies and Harnesses parts.
Each section is built on its own: a bug or bad data in one becomes an 'unknown' line there, never a crash."""

from __future__ import annotations

import time
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from typing import Any

from egbar import items, money
from egbar.config import Config, check_value, server_name
from egbar.model import (
    Action,
    Event,
    ItemView,
    Level,
    Line,
    Link,
    Notice,
    Problem,
    Section,
    SourceResult,
    Status,
)
from egbar.state import State

STALE_PLAN_S = 6 * 3600
EVENTS_KEPT = 20
TOP_UP = "https://platform.deepseek.com/top_up"
LATER_S = 7 * 86400  # "Not now" on the Found card: ask again after a week
MODEL_ITEMS = (  # line text start -> item, for the mixed Usage lines (anything else is a per-model line)
    ("NVIDIA:", "nvidia"),
    ("Groq:", "groq"),
    ("Cerebras:", "cerebras"),
    ("Gemini:", "gemini"),
    ("Cohere:", "cohere"),
    ("Cloudflare:", "cloudflare"),
    ("Refused requests", "proxy"),
    ("Proxy today", "proxy"),
)

NAMES = (  # upstream model id fragment -> name shown
    ("nemotron-3.5-super", "Nemotron 3.5 Super"),
    ("nemotron-3-ultra", "Nemotron Ultra"),
    ("nemotron-3.5-lightning", "Nemotron Lightning"),
    ("mistral-large", "Mistral Large 4"),
    ("laguna", "Poolside Laguna"),
    ("minimax", "MiniMax"),
    ("kimi", "Kimi K3.1 Pro"),
    ("gemini-3.5-flash-lite", "Gemini 3.5 Flash-Lite"),
    ("rerank-v5", "Cohere rerank"),
    ("embed-v5", "Cohere embed"),
    ("bge-m3", "Cloudflare bge-m3"),
)
PROVIDER_NAMES = {"groq": "Groq", "cerebras": "Cerebras"}
ALIAS_PROVIDER = {
    "cheap-first": "cerebras",
    "gemini-flash": "gemini",
    "groq-fast": "groq",
    "cohere-rerank": "cohere",
    "cohere-embed": "cohere",
    "cf-embed": "openai",
}
ALIAS_MODEL = {
    "gemini-flash": "gemini-3.5-flash-lite",
    "cohere-rerank": "rerank-v5",
    "cohere-embed": "embed-v5",
    "cf-embed": "bge-m3",
    "groq-fast": "Groq gpt-oss-120b",
}


# ---------- small helpers ----------
def plural(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def ago(seconds: float) -> str:
    s = int(max(0, seconds))
    return "just now" if s < 60 else f"{s // 60} min ago" if s < 3600 else f"{s // 3600} h ago"


def pct_level(p: int, cfg: Config) -> Level:
    t = cfg.thresholds
    return "good" if p < t.plan_warn else "warn" if p < t.plan_bad else "bad"


def ok_level(good: bool) -> Level:
    return "good" if good else "bad"


def provider(r: dict[str, Any]) -> str | None:
    """Provider of a usage row. Old rows have no provider field: tell it from the model id."""
    p = r.get("provider")
    if p:
        return str(p)
    m = str(r.get("model") or "")
    if not m:
        return None
    if m in ALIAS_PROVIDER:
        return ALIAS_PROVIDER[m]
    if m.startswith("openai/gpt-oss") or "groq" in m:
        return "groq"
    if m.startswith("gpt-oss"):
        return "cerebras"
    if m.startswith("gemini"):
        return "gemini"
    if m.startswith(("rerank-", "embed-")):
        return "cohere"
    if m.startswith("@cf/"):
        return "openai"
    return "nvidia_nim"


def is_busy(r: dict[str, Any]) -> bool:
    """Refused for a rate limit: the next model in the chain answered."""
    e = str(r.get("error"))
    return "429" in e or "RateLimitError" in e


def model_name(r: dict[str, Any]) -> str:
    m = str(r.get("model") or "")
    if not m:
        return "Unknown model"
    if "gpt-oss" in m or m == "cheap-first":
        p = provider(r) or "unknown"
        return f"{PROVIDER_NAMES.get(p, p)} gpt-oss-120b"
    m = ALIAS_MODEL.get(m, m)
    return next((n for frag, n in NAMES if frag in m), m.split("/")[-1])


def day_start(now: float) -> float:
    t = time.localtime(now)
    return time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 0, 0, 0, 0, 0, -1))


def free_models(rows: list[dict[str, Any]], now: float) -> dict[str, Any]:
    """Today's calls through the proxy, per model, plus live headroom (port of the old free_models)."""
    t0 = day_start(now)
    rows = sorted((r for r in rows if r["ts"] >= t0), key=lambda r: r["ts"])
    refused = [r for r in rows if not r.get("model")]
    rows = [r for r in rows if r.get("model")]
    cached = [r for r in rows if r.get("cache")]
    rows = [r for r in rows if not r.get("cache")]
    nv = [r for r in rows if provider(r) == "nvidia_nim"]
    by = Counter(provider(r) for r in rows)
    per: dict[str, dict[str, Any]] = {}
    for r in rows:
        d = per.setdefault(model_name(r), {"n": 0, "ok": 0, "busy": 0, "ms": [], "last": 0, "in": 0, "out": 0})
        d["n"] += 1
        d["ok"] += bool(r.get("ok"))
        d["busy"] += is_busy(r)
        d["last"] = r["ts"]
        d["in"] += int(r.get("in") or 0)
        d["out"] += int(r.get("out") or 0)
        if r.get("ok") and r.get("ms"):
            d["ms"].append(r["ms"])

    def left(p: str) -> dict[str, Any] | None:
        return next((r for r in reversed(rows) if provider(r) == p and r.get("rl_req") is not None), None)

    def busy(since: float) -> int:
        return sum(is_busy(r) for r in nv if r["ts"] > now - since)

    groq_left, cb_left = left("groq"), left("cerebras")
    return {
        "per": sorted(per.items(), key=lambda kv: -kv[1]["n"]),
        "nv_today": len(nv),
        "nv_min": sum(r["ts"] > now - 60 for r in nv),
        "nv_busy_today": busy(86400),
        "nv_busy_5m": busy(300),
        "groq_today": by["groq"],
        "groq_left": groq_left.get("rl_req") if groq_left else None,
        "groq_tok": groq_left.get("rl_tok") if groq_left else None,
        "cb_today": by["cerebras"],
        "cb_left": cb_left.get("rl_req") if cb_left else None,
        "cb_tok": cb_left.get("rl_tok") if cb_left else None,
        "gemini_today": by["gemini"],
        "gemini_busy": sum(provider(r) == "gemini" and not r.get("ok") for r in rows),
        "cf_today": sum(
            provider(r) == "openai" and ("@cf/" in str(r.get("model")) or r.get("model") == "cf-embed") for r in rows
        ),
        "refused": len(refused),
        "refused_last": refused[-1]["ts"] if refused else None,
        "other_fails": sum(not r.get("ok") and not is_busy(r) for r in rows),
        "tok_in": sum(int(r.get("in") or 0) for r in rows),
        "tok_out": sum(int(r.get("out") or 0) for r in rows),
        "cache_hits": len(cached),
    }


def record_events(state: State, problems: list[Problem], now: float) -> list[Event]:
    """Keep the last 20 changes (a problem starting or clearing). Newest first."""
    with state.lock:
        before = set(state.get("open", []))
        cur = {p.text for p in problems}
        ev = list(state.get("events", []))
        ev += [{"t": now, "text": x, "kind": "started"} for x in sorted(cur - before)]
        ev += [{"t": now, "text": x, "kind": "cleared"} for x in sorted(before - cur)]
        ev = ev[-EVENTS_KEPT:]
        state.set("events", ev)
        state.set("open", sorted(cur))
    out = []
    for e in reversed(ev):
        if isinstance(e, dict) and e.get("kind") in ("started", "cleared"):
            out.append(Event(t=float(e.get("t", 0)), text=str(e.get("text", "")), kind=e["kind"]))
    return out


def _counter(state: State, name: str, checked_at: float, miss: bool) -> int:
    """Consecutive misses of one source, counted once per check (not once per screen update)."""
    with state.lock:
        seen = state.get(f"{name}_seen")
        n = int(state.get(f"{name}_miss", 0))
        if seen != checked_at:
            n = n + 1 if miss else 0
            state.set(f"{name}_seen", checked_at)
            state.set(f"{name}_miss", n)
        return n


def tag(key: str, lines: list[Line]) -> list[Line]:
    return [replace(line, item=key) for line in lines]


# ---------- the builder ----------
class Builder:
    def __init__(self, results: dict[str, SourceResult], state: State, cfg: Config, now: float) -> None:
        self.r = results
        self.state = state
        self.cfg = cfg
        self.now = now
        self.problems: list[Problem] = []
        self.notices: list[Notice] = []
        self.server = server_name(cfg)  # what the screens call the home server

    def get(self, name: str) -> SourceResult:
        return self.r.get(name) or SourceResult.fail(name, "not checked yet")

    # --- what shows (egbar.items) ---
    _found: set[str] | None = None

    def clis(self) -> list[dict[str, Any]]:
        c = self.get("clis")
        return list(c.data.get("tools", [])) if c.ok else []

    def found_now(self) -> set[str]:
        """Items seen in this check. A source that answered with an error counts too: the thing is there but failing
        (the server off, a crashed check), and that must show. Plain absence (not installed, no key, never used) does
        not."""

        def there(name: str, present: bool) -> bool:
            r = self.get(name)
            if r.ok:
                return present
            return r.error != "not checked yet" and "missing" not in r.error

        out = {"events"}
        lm, cp, t = (self.get(n) for n in ("local_models", "claude_plan", "tailscale"))
        checks = [
            ("proxy", there("proxy_routes", bool(self.get("proxy_routes").data.get("routes")))),
            ("local_models", there("local_models", bool(lm.ok and lm.data.get("using")))),
            ("claude_plan", there("claude_plan", bool(cp.ok and cp.data.get("age") is not None))),
            ("deepseek", there("deepseek", True)),
            ("forge", there("forge", self.forge_info() is not None)),
            ("tailscale", there("tailscale", bool(t.ok and t.data.get("state") in ("on", "off")))),
        ]
        for key, src in (("claude_code", "claude_sessions"), ("opencode", "opencode"), ("agent_deck", "agent_deck")):
            r = self.get(src)
            checks.append((key, there(src, bool(r.ok and r.data.get("installed")))))
        fm = self.fm()
        checks += [
            ("free_models", bool(fm["per"])),
            ("nvidia", fm["nv_today"] > 0),
            ("groq", fm["groq_left"] is not None or fm["groq_today"] > 0),
            ("cerebras", fm["cb_left"] is not None or fm["cb_today"] > 0),
            ("gemini", fm["gemini_today"] > 0),
            ("cohere", isinstance((self.forge_info() or {}).get("cohere_month"), int)),
            ("cloudflare", fm["cf_today"] > 0),
        ]
        out |= {key for key, seen in checks if seen}
        for tool in self.clis():
            if tool["installed"] or tool["running"]:
                out.add(items.cli_key(tool["program"]))
        return out

    def found(self) -> set[str]:
        """Items ever seen on this computer (kept in the state file, so a tool that is briefly away stays found)."""
        if self._found is None:
            try:
                now = self.found_now()
            except Exception:  # bad data in one source must not hide everything
                now = set()
            with self.state.lock:
                seen = set(self.state.get("found", [])) | now
                self.state.set("found", sorted(seen))
            self._found = seen
        return self._found

    def later(self, key: str) -> bool:
        until = self.state.get("later", {}).get(key)
        return isinstance(until, (int, float)) and until > self.now

    def asking(self, key: str) -> bool:
        return self.cfg.setup_done and key in self.found() and key not in self.cfg.show and not self.later(key)

    def shown(self, key: str) -> bool:
        if key in self.cfg.show:
            return self.cfg.show[key]
        if key not in self.found():
            return False
        return not self.later(key)

    def item_views(self) -> list[ItemView]:
        found = self.found()
        rows = [(i.key, self.server if i.key == "forge" else i.name, i.section, i.about) for i in items.ITEMS]
        custom = {h.program for h in self.cfg.harnesses}
        for tool in self.clis():
            key = items.cli_key(tool["program"])
            if tool["program"] in custom or key in found or key in self.cfg.show:
                about = "Your own harness" if tool["program"] in custom else "Command-line harness"
                rows.append((key, tool["name"], "harnesses", f"{about} ({tool['program']})"))
        return [ItemView(k, n, sec, about, k in found, self.shown(k), self.asking(k)) for k, n, sec, about in rows]

    # --- shared facts ---
    def http_ok(self) -> bool | None:
        pr = self.get("proxy_routes")
        if not pr.ok:
            return None
        return bool(pr.data.get("using"))

    def forge_info(self) -> dict[str, Any] | None:
        f = self.get("forge")
        return f.data.get("info") if f.ok else None

    def tailscale_on(self) -> bool:
        t = self.get("tailscale")
        return t.ok and t.data.get("state") == "on"

    # --- problems (port of collect()) ---
    def find_problems(self) -> tuple[bool, bool]:
        """Returns (forge_up, forge_grace)."""
        f = self.get("forge")
        info = self.forge_info()
        http_ok = self.http_ok()
        grace = False
        if f.error == "not checked yet" or not self.cfg.forge.ssh_host:  # not set up: nothing to watch
            return False, False
        miss = _counter(self.state, "forge", f.checked_at, info is None)
        th = self.cfg.thresholds
        if info is None and http_ok and miss < 3:
            grace = True  # serving but the check was slow (e.g. just booted): alert only if it lasts 3 checks
        elif info is None:
            fix = "Use Wake server below; if it stays off, check its power."
            if not self.tailscale_on():
                fix += " Away from home? Turn Tailscale on (it is off on this computer)."
            text = f.error if f.error.startswith(self.server) else f"{self.server} check failed: {f.error}"
            self.problems.append(Problem(text, fix))
        else:
            fg = self.cfg.forge
            host = fg.ssh_host
            pc = check_value("proxy_container", fg.proxy_container)
            if pc and info["proxy"] != "healthy":
                folder = check_value("proxy_dir", fg.proxy_dir)
                start = f"cd {folder} && docker compose up -d && " if folder else ""
                self.problems.append(
                    Problem(f"AI proxy is {info['proxy']}", f"ssh {host} '{start}docker logs --tail 30 {pc}'")
                )
            with self.state.lock:
                prev = self.state.get("restarts")
                if self.state.get("restarts_seen") != f.checked_at:
                    self.state.set("restarts_prev", prev)
                    self.state.set("restarts", info["restarts"])
                    self.state.set("restarts_seen", f.checked_at)
                before = self.state.get("restarts_prev")
            if pc and isinstance(before, int) and info["restarts"] > before:
                self.problems.append(
                    Problem("AI proxy restarted since the last check", f"ssh {host} 'docker logs --tail 50 {pc}'")
                )
            cs = check_value("panel_service", fg.panel_service)
            if cs and info["ctrl"] != "active":
                self.problems.append(
                    Problem(
                        f"Control panel is {info['ctrl'] or 'unknown'}",
                        f"ssh {host} 'sudo systemctl restart {cs}; journalctl -u {cs} -n 30 --no-pager'",
                    )
                )
            bs = check_value("backup_service", fg.backup_service)
            ms = check_value("copy_service", fg.copy_service)
            if bs and (info["backup"] != "success" or (ms and info["mirror"] != "success")):
                units = f"-u {bs}" + (f" -u {ms}" if ms else "")
                self.problems.append(
                    Problem("Last backup or backup copy failed", f"ssh {host} 'journalctl {units} -n 40 --no-pager'")
                )
            if info["disk"] >= th.disk_bad:
                self.problems.append(
                    Problem(
                        f"Disk {info['disk']}% full", f"ssh {host} 'sudo du -xh / --max-depth=2 | sort -h | tail -15'"
                    )
                )
            if _ram(info) < th.ram_low_dec():
                self.problems.append(
                    Problem(f"Only {info['ram_gb']} GB memory free", f"ssh {host} 'docker stats --no-stream'")
                )
            pr = self.get("proxy_routes")
            if pr.ok:
                http_miss = _counter(self.state, "http", pr.checked_at, not http_ok)
                if info["proxy"] == "healthy" and http_miss >= 2:  # one slow answer is not an outage
                    self.problems.append(
                        Problem(
                            "Proxy is up on the server but this computer cannot reach port 4000",
                            "Check you are on the home network, or turn Tailscale on.",
                        )
                    )
        return info is not None, grace

    def find_notices(self) -> None:
        """Low balances: an alert in the panel the owner can dismiss, not a problem (the menu bar stays as it is).
        Empty is its own key, so dismissing 'low' still shows 'empty' when it gets there."""
        ds = self.get("deepseek")
        if not ds.ok or not self.shown("deepseek"):
            return
        bal = ds.data["balance"]
        if not bal < self.cfg.thresholds.deepseek_low_dec():
            return
        empty = bal <= 0
        self.notices.append(
            Notice(
                "deepseek_empty" if empty else "deepseek_low",
                f"DeepSeek balance {'empty' if empty else 'low'}: {money.usd(bal)}",
                "DeepSeek is the paid fallback when the free models cannot be reached; top up to keep it working.",
                Action("url", TOP_UP, label="Top up"),
            )
        )

    # --- sections ---
    def proxies(self) -> Section:
        lines: list[Line] = []
        pr = self.get("proxy_routes")
        if not pr.ok:
            lines.append(Line(f"AI proxy: unknown ({pr.error})", "quiet"))
        else:
            using = pr.data.get("using")
            routes = pr.data.get("routes", [])
            up = next((r for r in routes if r["up"]), None)
            if up:
                lines.append(
                    Line(
                        f"AI proxy: up via {using} ({up['ms']} ms)",
                        "good",
                        "The tools use the first route that answers.",
                    )
                )
            else:
                lines.append(
                    Line(
                        "AI proxy: not reachable on any route", "bad", "Tunnel, home network and Tailscale all failed."
                    )
                )
            for r in routes:
                state = f"up · {r['ms']} ms" if r["up"] else f"down ({r['error']})"
                lines.append(
                    Line(f"{r['name'].capitalize()} {r['addr']}: {state}", "good" if r["up"] else "quiet", sub=True)
                )
        lm = self.get("local_models")
        if not lm.ok:
            lines.append(Line(f"Local models: unknown ({lm.error})", "quiet", item="local_models"))
        else:
            routes = lm.data.get("routes", [])
            detail = " · ".join(
                f"{r['name']} {r['addr']}: " + (f"up {r['ms']} ms" if r["up"] else f"down ({r['error']})")
                for r in routes
            )
            if lm.data.get("using"):
                lines.append(
                    Line(f"Local models (router :8080): up via {lm.data['using']}", "good", detail, item="local_models")
                )
            else:
                lines.append(Line("Local models (router :8080): not answering", "warn", detail, item="local_models"))
        lines.append(self.best_now())
        return Section("proxies", "Proxies", [replace(line, item=line.item or "proxy") for line in lines])

    def best_now(self) -> Line:
        fm = self.fm()
        if self.forge_info() is None and not self.http_ok():
            best = f"DeepSeek Flash ({self.server} proxy unreachable)"
        elif not self.http_ok():
            best = "DeepSeek Flash (this computer cannot reach the proxy)"
        elif fm["nv_busy_5m"]:
            best = "cheap-first: Cerebras, then Groq, then Gemini (NVIDIA rate-limited in the last 5 min)"
        else:
            best = "Nemotron 3.5 Super (free, reads images, no recent limits)"
        why = best[best.index("(") + 1 : -1] if "(" in best else ""
        return Line(f"Best now: {best.split(' (')[0]}", "best", why)

    _fm: dict[str, Any] | None = None

    def usage_rows(self) -> tuple[list[dict[str, Any]], str]:
        local = self.get("usage_log")
        rows = list(local.data.get("rows", [])) if local.ok else []
        f = self.get("forge")
        rows += list(f.data.get("rows") or [])
        note = ""
        if not f.ok:
            at = f.data.get("rows_at")
            if at:
                when = time.strftime("%H:%M", time.localtime(at))
                note = f"{self.server} unreachable: server calls are from the last copy ({when})"
            else:
                note = f"{self.server} unreachable: only this computer's log is counted"
        return rows, note

    def fm(self) -> dict[str, Any]:
        if self._fm is None:
            rows, note = self.usage_rows()
            self._fm = free_models(rows, self.now)
            self._fm["note"] = note
        return self._fm

    def plan_lines(self) -> list[Line]:
        cp = self.get("claude_plan")
        if not cp.ok:
            return [Line(f"Claude plan: unknown ({cp.error})", "quiet")]
        plan, age = cp.data["plan"], cp.data["age"]
        fresh = age is not None and age < STALE_PLAN_S
        if age is None or not plan:
            return [Line("Claude plan: no data yet", "quiet", "Written by the Claude Code status line.")]
        bits = []
        if "five_hour" in plan:
            bits.append(f"5 h {plan['five_hour']}%")
        if "seven_day" in plan:
            bits.append(f"week {plan['seven_day']}%")
        worst = max(plan.values())
        if fresh:
            return [
                Line(
                    f"Claude plan · {' · '.join(bits)}",
                    pct_level(worst, self.cfg),
                    f"Updated {ago(age)} by the Claude Code status line.",
                    meter=min(100, plan.get("five_hour", worst)),
                )
            ]
        days = int(age // 86400)
        when = f"{days} d ago" if days else f"{int(age // 3600)} h ago"
        return [
            Line(
                f"Claude plan · last seen {when}",
                "quiet",
                f"Then: {' · '.join(bits)}. Only Claude Code sessions update this; the Claude app does not report it.",
            )
        ]

    def model_lines(self) -> list[Line]:
        """Usage lines from the proxy log, each tagged with its item (provider, per-model calls, proxy totals)."""

        def item_of(text: str) -> str:
            return next((key for start, key in MODEL_ITEMS if text.startswith(start)), "free_models")

        return [replace(line, item=item_of(line.text)) for line in self._model_lines()]

    def _model_lines(self) -> list[Line]:
        fm = self.fm()
        th = self.cfg.thresholds
        lines: list[Line] = []
        for n, d in fm["per"][:7]:
            real = d["n"] - d["busy"]
            ok_pct = round(100 * d["ok"] / real) if real else 100
            bits = [f"{ok_pct}% ok"]
            if d["busy"]:
                bits.append(f"{d['busy']} busy (another model answered)")
            if d["ms"]:
                bits.append(f"{sum(d['ms']) / len(d['ms']) / 1000:.1f} s average")
            bits += [f"last used {ago(self.now - d['last'])}", f"{d['in']:,} tokens in / {d['out']:,} out"]
            lvl: Level = "good" if ok_pct >= 90 else "warn" if ok_pct >= 60 else "bad"
            lines.append(Line(f"{n} · {plural(d['n'], 'call')}", lvl, " · ".join(bits)))
        if not fm["per"]:
            lines.append(Line("No free-model calls yet today", "quiet", fm["note"]))
        elif fm["note"]:
            lines.append(Line("Server calls may be missing", "quiet", fm["note"]))
        rpm = th.nvidia_rpm
        nv_level: Level = "bad" if fm["nv_min"] >= rpm else "warn" if fm["nv_min"] >= rpm * 0.75 else "plain"
        busy_txt = (
            f" · NVIDIA said busy {fm['nv_busy_today']}x today and a backup model answered"
            if fm["nv_busy_today"]
            else ""
        )
        if not fm["nv_today"]:
            nv_level = "quiet"
        lines.append(
            Line(
                f"NVIDIA: {fm['nv_min']} / ~{rpm} this minute",
                nv_level,
                f"{fm['nv_today']} calls today{busy_txt}. NVIDIA does not publish per-model limits; "
                f"~{rpm} a minute is the usual free cap.",
                meter=min(100, round(100 * fm["nv_min"] / rpm)) if fm["nv_min"] else None,
            )
        )
        if fm["groq_left"] is not None:
            lines.append(
                Line(
                    f"Groq: {int(fm['groq_left']):,} requests left today",
                    "warn" if fm["groq_left"] < 100 else "plain",
                    f"{int(fm['groq_tok'] or 0):,} tokens a minute left · {fm['groq_today']} calls today "
                    "(from Groq's own rate-limit headers)",
                    low=fm["groq_left"] < 100,
                )
            )
        elif fm["groq_today"]:
            lines.append(
                Line(
                    f"Groq: {plural(fm['groq_today'], 'call')} today",
                    "plain",
                    "Requests left appear after the next call.",
                )
            )
        if fm["cb_left"] is not None:
            lines.append(
                Line(
                    f"Cerebras: {int(fm['cb_left']):,} requests left today",
                    "warn" if fm["cb_left"] < 100 else "plain",
                    f"{int(fm['cb_tok'] or 0):,} tokens left today · {plural(fm['cb_today'], 'call')} today · "
                    "5 a minute "
                    "(from Cerebras's own rate-limit headers; it serves cheap-first)",
                    low=fm["cb_left"] < 100,
                )
            )
        elif fm["cb_today"]:
            lines.append(Line(f"Cerebras: {plural(fm['cb_today'], 'call')} today"))
        if fm["gemini_today"]:
            lines.append(
                Line(
                    f"Gemini: {plural(fm['gemini_today'], 'call')} today",
                    "warn" if fm["gemini_busy"] else "plain",
                    (
                        f"{fm['gemini_busy']} refused (busy or over quota); NVIDIA answered instead · "
                        if fm["gemini_busy"]
                        else ""
                    )
                    + "Google publishes no free-tier number: see AI Studio > Rate limits",
                )
            )
        co = (self.forge_info() or {}).get("cohere_month")
        if isinstance(co, int):
            cm = th.cohere_month
            lines.append(
                Line(
                    f"Cohere: {co} / {cm:,} calls this month",
                    "bad" if co >= cm * 0.9 else "warn" if co >= cm * 0.75 else "plain",
                    "Trial key: rerank and embeddings for testing, not for production or commercial use",
                    low=co >= cm * 0.75,
                )
            )
        if fm["cf_today"]:
            lines.append(
                Line(
                    f"Cloudflare: {plural(fm['cf_today'], 'embedding call')} today",
                    "plain",
                    "Free 10,000 Neurons a day for the whole account, reset at 01:00 (00:00 UTC)",
                )
            )
        if fm["refused"]:
            recent = self.now - fm["refused_last"] < 1800
            lines.append(
                Line(
                    f"Refused requests: {fm['refused']}",
                    "warn" if recent else "quiet",
                    "The proxy turned these away before any model ran (usually a wrong or missing key); "
                    f"last {ago(self.now - fm['refused_last'])}. If you did not cause it, check who has the proxy key.",
                )
            )
        if not (fm["tok_in"] or fm["tok_out"] or fm["cache_hits"]):
            return lines
        lines.append(
            Line(
                f"Proxy today: {fm['tok_in'] + fm['tok_out']:,} tokens",
                "quiet",
                f"{fm['tok_in']:,} in · {fm['tok_out']:,} out"
                + (f" · {fm['cache_hits']} answered from cache" if fm["cache_hits"] else "")
                + (f" · {fm['other_fails']} other failed call(s)" if fm["other_fails"] else ""),
            )
        )
        return lines

    def opencode_usage_lines(self) -> list[Line]:
        ou = self.get("opencode_usage")
        if not ou.ok:
            return [Line(f"OpenCode today: unknown ({ou.error})", "quiet")]
        if not ou.data.get("installed"):
            return []
        cost = ou.data.get("cost")
        tokens = ou.data["in"] + ou.data["out"]
        if not ou.data["sessions"] and not tokens:
            return [Line("OpenCode today: no sessions yet", "quiet")]
        models = " · ".join(
            f"{m['id']} {plural(m['steps'], 'step')}" + (f" {money.usd_fine(m['cost'])}" if m["cost"] else "")
            for m in ou.data["models"][:5]
        )
        return [
            Line(
                f"OpenCode today: {plural(ou.data['sessions'], 'session')} · {tokens:,} tokens"
                + (f" · {money.usd_fine(cost)}" if isinstance(cost, Decimal) and cost else ""),
                "plain",
                f"{plural(ou.data['prompts'], 'prompt')} · {ou.data['in']:,} in / {ou.data['out']:,} out · "
                f"{ou.data['cache_read']:,} from cache" + (f" · {models}" if models else ""),
            )
        ]

    def deepseek_lines(self) -> list[Line]:
        ds = self.get("deepseek")
        low = self.cfg.thresholds.deepseek_low_dec()
        if not ds.ok:
            return [Line("DeepSeek balance: unknown", "quiet", ds.error)]
        bal, spent = ds.data["balance"], ds.data["spent"]
        return [
            Line(
                f"DeepSeek: {money.usd(bal)} left",
                "warn" if bal < low else "good",
                f"{money.usd(spent)} spent today (from the balance change, exact). "
                f"Paid per token; alerts under {money.usd(low)}.",
                Action("url", TOP_UP, label="Top up"),
                low=bal < low,
            )
        ]

    def usage(self) -> Section:
        lines = tag("claude_plan", self.plan_lines())
        lines += self.model_lines()
        lines += tag("opencode", self.opencode_usage_lines())
        lines += tag("deepseek", self.deepseek_lines())
        return Section("usage", "Usage", lines)

    def harnesses(self, forge_up: bool, grace: bool) -> Section:
        lines: list[Line] = []
        ad = self.get("agent_deck")
        deck_by_claude = {}
        if ad.ok and ad.data.get("installed"):
            deck_by_claude = {s["claude_session_id"]: s["id"] for s in ad.data["sessions"] if s["claude_session_id"]}

        cs = self.get("claude_sessions")
        if not cs.ok:
            lines.append(Line(f"Claude Code: unknown ({cs.error})", "quiet"))
        elif not cs.data.get("installed"):
            lines.append(Line("Claude Code: not installed", "quiet"))
        else:
            ss = cs.data["sessions"]
            busy = sum(s["status"] == "busy" for s in ss)
            if not ss:
                lines.append(Line("Claude Code: no sessions open", "quiet", action=Action("claude_app", label="Open")))
            else:
                lines.append(Line(f"Claude Code: {busy} busy · {len(ss) - busy} idle", "good" if busy else "plain"))
            for s in ss[:6]:
                where = "Claude app" if s["desktop"] else "terminal"
                if s["desktop"]:
                    act = Action("claude_app")
                elif s["id"] in deck_by_claude:
                    act = Action("agent_deck", deck_by_claude[s["id"]])
                    where = "Agent Deck"
                else:
                    act = Action("terminal", cwd=s["cwd"])
                lines.append(
                    Line(
                        f"{s['name']} · {s['status']}",
                        "good" if s["status"] == "busy" else "plain",
                        f"{s['cwd'] or 'no folder'} · {where} · pid {s['pid']}",
                        act,
                        sub=True,
                    )
                )

        n_claude = len(lines)
        oc = self.get("opencode")
        if not oc.ok:
            lines.append(Line(f"OpenCode: unknown ({oc.error})", "quiet"))
        elif not oc.data.get("installed"):
            lines.append(Line("OpenCode: not installed", "quiet"))
        elif not oc.data.get("running"):
            lines.append(
                Line(
                    "OpenCode: service not running",
                    "quiet",
                    "Start it with: opencode service start",
                    Action("opencode_app"),
                )
            )
        else:
            sess = oc.data.get("sessions")
            if sess is None:
                lines.append(
                    Line("OpenCode: service running (sessions unknown)", "plain", oc.error, Action("opencode_app"))
                )
            else:
                active = sum(s["active"] for s in sess)
                lines.append(
                    Line(
                        f"OpenCode: service running · {active} active",
                        "good" if active else "plain",
                        f"Service at {oc.data.get('url', '')}",
                        Action("opencode_app"),
                    )
                )
                for s in sess[:4]:
                    lines.append(
                        Line(
                            f"{s['title']} · {'active' if s['active'] else 'last ' + ago(self.now - s['last'])}",
                            "good" if s["active"] else "plain",
                            f"{s['cwd'] or 'no folder'} · {s['model']}",
                            Action("opencode_session", s["id"], cwd=s["cwd"]),
                            sub=True,
                        )
                    )

        n_opencode = len(lines)
        if not ad.ok:
            lines.append(Line(f"Agent Deck: unknown ({ad.error})", "quiet"))
        elif ad.data.get("installed"):
            c = ad.data["counts"]
            bits = [f"{c[k]} {k}" for k in ("running", "waiting", "idle", "error") if c.get(k)]
            lvl: Level = "warn" if c.get("waiting") else "good" if c.get("running") else "plain"
            lines.append(
                Line(f"Agent Deck: {' · '.join(bits) or 'no sessions'}", lvl, action=Action("agent_deck", label="Open"))
            )
            for s in [s for s in ad.data["sessions"] if s["status"] in ("running", "waiting")][:4]:
                lines.append(
                    Line(
                        f"{s['title']} · {s['status']}",
                        "warn" if s["status"] == "waiting" else "good",
                        f"{s['cwd']} · {s['tool']}",
                        Action("agent_deck", s["id"]),
                        sub=True,
                    )
                )

        n_deck = len(lines)
        ctrl = Action("url", self.cfg.forge.ctrl_url, label="Control panel") if self.cfg.forge.ctrl_url else None
        n = self.server
        if not self.cfg.forge.ssh_host:
            lines.append(
                Line(f"{n}: not set up", "quiet", "Add its ssh name and addresses in Settings > Home server.", ctrl)
            )
        elif forge_up:
            lines.append(Line(f"{n}: reachable", "good", "Read-only health check over ssh every minute.", ctrl))
        elif grace:
            lines.append(Line(f"{n}: slow to answer, proxy serving", "warn", action=ctrl))
        else:
            f = self.get("forge")
            reason = (f.error or "unknown").removeprefix(f"{n} ")
            lines.append(Line(f"{n}: {reason}", "bad" if f.error != "not checked yet" else "quiet", action=ctrl))
        keys = (
            ["claude_code"] * n_claude
            + ["opencode"] * (n_opencode - n_claude)
            + ["agent_deck"] * (n_deck - n_opencode)
            + ["forge"] * (len(lines) - n_deck)
        )
        lines = [replace(line, item=key) for line, key in zip(lines, keys, strict=True)]
        return Section("harnesses", "Harnesses", lines + self.cli_lines())

    def cli_lines(self) -> list[Line]:
        """Other harnesses by program name: the known command-line tools and the owner's own."""
        c = self.get("clis")
        if not c.ok:
            custom = [h.name for h in self.cfg.harnesses]
            if not custom:
                return []
            return [Line(f"Other harnesses: unknown ({c.error})", "quiet", ", ".join(custom))]
        lines = []
        for t in self.clis():
            n = int(t["running"])
            where = t["path"] or "not found on this computer"
            if n:
                text, level = f"{t['name']}: {n} running", "good"
            elif t["installed"]:
                text, level = f"{t['name']}: not running", "plain"
            else:
                text, level = f"{t['name']}: not installed", "quiet"
            lines.append(
                Line(
                    text,
                    level,
                    f"Watched by its program name '{t['program']}' · {where}",
                    item=items.cli_key(t["program"]),
                )
            )
        return lines

    def forge(self, grace: bool) -> Section:
        f = self.get("forge")
        info = self.forge_info()
        if not self.cfg.forge.ssh_host:
            lines = [Line("Not set up", "quiet", "Add its ssh name and addresses in Settings > Home server.")]
        elif grace:
            lines = [
                Line(
                    "Health check slow; the AI proxy is answering",
                    "warn",
                    f"{f.error}. Usual right after a power cut while the server boots. Alerts if it lasts 3 checks.",
                )
            ]
        elif info is None:
            reason = (f.error or "unknown").removeprefix(f"{self.server} ")
            checked = f.error != "not checked yet"
            lines = [Line(f"No health data: {reason}" if checked else "Not checked yet", "bad" if checked else "quiet")]
        else:
            fg = self.cfg.forge
            lines = []  # only what the owner named in Settings is checked, so only that shows
            if check_value("proxy_container", fg.proxy_container):
                lines.append(
                    Line(
                        f"AI proxy: {info['proxy']} (restarts {info['restarts']})", ok_level(info["proxy"] == "healthy")
                    )
                )
            if check_value("panel_service", fg.panel_service):
                lines.append(Line(f"Control panel: {info['ctrl']}", ok_level(info["ctrl"] == "active")))
            if check_value("backup_service", fg.backup_service):
                copy = bool(check_value("copy_service", fg.copy_service))
                backups_ok = info["backup"] == "success" and (not copy or info["mirror"] == "success")
                lines.append(
                    Line(
                        "Backups: ok" if backups_ok else "Backups: failed",
                        ok_level(backups_ok),
                        f"Backup {info['backup'] or 'unknown'} "
                        f"(last run {(info['backup_at'] or 'unknown').replace('T', ' ')})"
                        + (f" · copy {info['mirror'] or 'unknown'}" if copy else ""),
                    )
                )
            lines.append(
                Line(
                    f"{plural(info['running'], 'container')} running · disk {info['disk']}% · {info['ram_gb']} GB free"
                )
            )
        return Section("forge", self.server, tag("forge", lines))

    def this_computer(self) -> Section:
        t = self.get("tailscale")
        if not t.ok:
            line = Line(f"Tailscale: unknown ({t.error})", "quiet")
        elif t.data["state"] == "on":
            line = Line(
                "Tailscale: on", "good", f"On ({t.data.get('address')}): {self.server} reachable from anywhere."
            )
        elif t.data["state"] == "off":
            line = Line(
                "Tailscale: off", "warn", f"Off: {self.server} and the free models only work on the home network."
            )
        else:
            line = Line("Tailscale: not installed", "quiet")
        return Section("this_computer", "This computer", tag("tailscale", [line]))

    def update_action(self) -> Action | None:
        u = self.get("update_check")
        if u.ok and u.data.get("newer"):
            return Action("update", str(u.data["latest"]), label="Install")
        return None


def _ram(info: dict[str, Any]) -> Decimal:
    try:
        return Decimal(str(info["ram_gb"]))
    except (InvalidOperation, KeyError):
        return Decimal("0")


def _guard(key: str, title: str, fn: Callable[[], Section]) -> Section:
    try:
        return fn()
    except Exception as e:  # a bug or bad data in one part must not take the rest down
        return Section(key, title, [Line(f"{title}: unknown (could not be shown: {type(e).__name__})", "quiet")])


def shown_notices(state: State, notices: list[Notice]) -> list[Notice]:
    """Leave out the ones the owner dismissed. A dismissal lasts until its condition clears, then it is forgotten,
    so the same alert comes back the next time (a top-up that runs low again)."""
    with state.lock:
        active = {n.key for n in notices}
        dismissed = [k for k in state.get("dismissed", []) if k in active]
        state.set("dismissed", dismissed)
    return [n for n in notices if n.key not in dismissed]


def dismiss(state: State, key: str) -> None:
    with state.lock:
        dismissed = list(state.get("dismissed", []))
        if key not in dismissed:
            dismissed.append(key)
        state.set("dismissed", dismissed)
    state.save()


def put_off(state: State, key: str, now: float | None = None) -> None:
    """'Not now' on the Found card: hide the item and ask again in a week."""
    now = time.time() if now is None else now
    with state.lock:
        later = dict(state.get("later", {}))
        later[key] = now + LATER_S
        state.set("later", later)
    state.save()


def _problem_item(p: Problem) -> str:
    """Every problem from find_problems is about the home server, except this computer not reaching the proxy."""
    return "proxy" if p.text.startswith("Proxy is up on the server") else "forge"


def build(results: dict[str, SourceResult], state: State, cfg: Config, now: float | None = None) -> Status:
    now = time.time() if now is None else now
    b = Builder(results, state, cfg, now)
    try:
        forge_up, grace = b.find_problems()
        b.problems = [replace(p, item=p.item or _problem_item(p)) for p in b.problems]
    except Exception as e:
        forge_up, grace = False, False
        b.problems.append(Problem(f"Status check failed: {type(e).__name__}", "Run: egbar --text"))
    problems = [p for p in b.problems if not p.item or b.shown(p.item)]
    try:
        b.find_notices()
    except Exception as e:  # a notice is a nicety: bad data there must not cost the rest
        b.notices = [Notice("notice_failed", f"Balance check could not be shown ({type(e).__name__})")]
    notices = shown_notices(state, b.notices)
    events = record_events(state, problems, now)
    sections: list[Section] = []
    for key, fn in (
        ("proxies", b.proxies),
        ("usage", b.usage),
        ("harnesses", lambda: b.harnesses(forge_up, grace)),
        ("forge", lambda: b.forge(grace)),
        ("this_computer", b.this_computer),
    ):
        sec = _guard(key, items.SECTIONS[key], fn)
        lines = [line for line in sec.lines if not line.item or b.shown(line.item)]
        if lines:
            sections.append(Section(sec.key, sec.title, lines))
    update = b.update_action()

    title_bits = []
    cp = b.get("claude_plan")
    plan = cp.data.get("plan", {}) if cp.ok else {}
    age = cp.data.get("age") if cp.ok else None
    fresh = age is not None and age < STALE_PLAN_S and b.shown("claude_plan")
    if fresh and "five_hour" in plan:
        title_bits.append(f"C {plan['five_hour']}%")
    try:
        if b.shown("nvidia") or (b.shown("proxy") and "nvidia" not in b.found()):  # NV 0 once the proxy is set up
            title_bits.append(f"NV {b.fm()['nv_today']}")
    except Exception:
        pass
    title = " · ".join(title_bits) or "EG"
    worst = max(plan.values()) if fresh and plan else 0
    level: Level = "bad" if problems else pct_level(worst, cfg)
    try:
        views = b.item_views()
    except Exception:
        views = []
    state.save()
    f = cfg.forge
    return Status(
        ts=now,
        title=title,
        level=level,
        problems=problems,
        events=events if b.shown("events") else [],
        sections=sections,
        forge_up=forge_up,
        links=[
            link
            for link in (
                Link("Open control panel", f.ctrl_url),
                Link("Open admin page", f.cockpit_url),
                Link("DeepSeek top-up", TOP_UP),
                Link("NVIDIA limits", "https://build.nvidia.com"),
            )
            if link.url  # server links only once set up in Settings
        ],
        update=update,
        notices=notices,
        items=views,
    )
