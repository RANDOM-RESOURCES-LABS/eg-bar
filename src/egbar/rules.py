"""Turn source results into what the bar shows: problems with fixes, sections of lines, title and level.

Nothing about one person's setup is built in: providers, models, model servers, balances and harnesses come from
what the sources found and what Settings names (egbar.items explains the item keys). Each section is built on its
own: a bug or bad data in one becomes an 'unknown' line there, never a crash."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import replace
from decimal import Decimal, InvalidOperation
from typing import Any

from egbar import items, money, usage
from egbar.config import BALANCE_KINDS, SERVER_KINDS, Config, Provider, check_value, server_name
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
LATER_S = 7 * 86400  # "Not now" on the Found card: ask again after a week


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
        cs = self.get("claude_sessions")
        checks = [
            ("proxy", there("proxy_routes", bool(self.get("proxy_routes").data.get("routes")))),
            ("local_models", there("local_models", bool(lm.ok and lm.data.get("using")))),
            ("claude_plan", there("claude_plan", bool(cp.ok and cp.data.get("age") is not None))),
            ("forge", there("forge", self.forge_info() is not None)),
            ("tailscale", there("tailscale", bool(t.ok and t.data.get("state") in ("on", "off")))),
            ("claude_app", bool(cs.ok and (cs.data.get("app") or {}).get("installed"))),
        ]
        for key, src in (("claude_code", "claude_sessions"), ("opencode", "opencode"), ("agent_deck", "agent_deck")):
            r = self.get(src)
            checks.append((key, there(src, bool(r.ok and r.data.get("installed")))))
        fm = self.fm()
        checks.append(("free_models", bool(fm["per"])))
        out |= {key for key, seen in checks if seen}
        out |= {items.provider_key(pid) for pid in fm["providers"]}
        out |= {items.provider_key(pid) for pid, n in fm["month"].items() if n and self.provider_cfg(pid)}
        for b in self.balances():
            if b["ok"] or not b.get("key_missing"):
                out.add(items.balance_key(b["kind"]))
        for srv in self.servers():
            if srv["up"] or srv["named"]:
                out.add(items.server_key(srv["kind"], srv["addr"]))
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
        made = {k for k in found | set(self.cfg.show) if not items.is_cli(k) and k not in items.BY_KEY}
        made |= {items.provider_key(p.id) for p in self.cfg.providers}
        made |= {items.balance_key(b.kind) for b in self.cfg.balances}
        for key in sorted(made):
            name, about = self.made_name(key)
            if name:
                rows.append((key, name, items.section_of(key), about))
        return [ItemView(k, n, sec, about, k in found, self.shown(k), self.asking(k)) for k, n, sec, about in rows]

    def made_name(self, key: str) -> tuple[str, str]:
        """Name and about for a provider, balance or model server item ("" when the key is not one)."""
        if key.startswith(items.PROVIDER_PREFIX):
            pid = key.removeprefix(items.PROVIDER_PREFIX)
            return usage.provider_name(pid, self.cfg), f"Calls today through the proxy (provider {pid})"
        if key.startswith(items.BALANCE_PREFIX):
            kind = key.removeprefix(items.BALANCE_PREFIX)
            named = next((b.name for b in self.cfg.balances if b.kind == kind and b.name), "")
            return named or f"{BALANCE_KINDS.get(kind, kind)} balance", "Balance left and spend today"
        if key.startswith(items.SERVER_PREFIX):
            kind, _, addr = key.removeprefix(items.SERVER_PREFIX).partition("@")
            srv = next((x for x in self.servers() if x["kind"] == kind and x["addr"] == addr), None)
            name = srv["name"] if srv else SERVER_KINDS.get(kind, kind)
            return f"{name} ({addr})", "Model server: up or not, its models"
        return "", ""

    def provider_cfg(self, pid: str) -> Provider | None:
        return usage.providers_by_id(self.cfg).get(pid)

    def balances(self) -> list[dict[str, Any]]:
        b = self.get("balances")
        return list(b.data.get("balances", [])) if b.ok else []

    def servers(self) -> list[dict[str, Any]]:
        m = self.get("model_servers")
        return list(m.data.get("servers", [])) if m.ok else []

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
        for b in self.balances():
            if not b["ok"] or not self.shown(items.balance_key(b["kind"])):
                continue
            bal, low = b["balance"], b["low"]
            if not bal < low:
                continue
            empty = bal <= 0
            self.notices.append(
                Notice(
                    f"{b['kind']}_{'empty' if empty else 'low'}",
                    f"{b['name']} balance {'empty' if empty else 'low'}: {money.amount(bal, b['currency'])}",
                    f"Calls paid from {b['name']} stop when it runs out; top up to keep them working.",
                    Action("url", b["top_up"], label="Top up") if b["top_up"] else None,
                )
            )

    # --- sections ---
    def proxies(self) -> Section:
        lines: list[Line] = []
        pr = self.get("proxy_routes")
        if not pr.ok:
            lines.append(Line(f"AI proxy: unknown ({pr.error})", "quiet"))
        elif pr.data.get("routes"):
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
                    Line("AI proxy: not reachable on any route", "bad", "Every route set up in Settings failed.")
                )
            for r in routes:
                state = f"up · {r['ms']} ms" if r["up"] else f"down ({r['error']})"
                lines.append(
                    Line(f"{r['name'].capitalize()} {r['addr']}: {state}", "good" if r["up"] else "quiet", sub=True)
                )
        lm = self.get("local_models")
        label = f"Local models on {self.server}"
        if not lm.ok:
            lines.append(Line(f"{label}: unknown ({lm.error})", "quiet", item="local_models"))
        elif lm.data.get("routes"):
            routes = lm.data.get("routes", [])
            detail = " · ".join(
                f"{r['name']} {r['addr']}: " + (f"up {r['ms']} ms" if r["up"] else f"down ({r['error']})")
                for r in routes
            )
            if lm.data.get("using"):
                lines.append(Line(f"{label}: up via {lm.data['using']}", "good", detail, item="local_models"))
            else:
                lines.append(Line(f"{label}: not answering", "warn", detail, item="local_models"))
        lines += self.server_lines()
        best = self.best_now()
        if best:
            lines.append(best)
        return Section(
            "proxies", items.SECTIONS["proxies"], [replace(line, item=line.item or "proxy") for line in lines]
        )

    def server_lines(self) -> list[Line]:
        """Model servers: the ones answering, the ones named in Settings, and found ones that stopped."""
        m = self.get("model_servers")
        if not m.ok:
            had = self.cfg.servers or any(k.startswith(items.SERVER_PREFIX) for k in self.found())
            return [Line(f"Model servers: unknown ({m.error})", "quiet", item="proxy")] if had else []
        lines = []
        seen = set()
        for srv in self.servers():
            key = items.server_key(srv["kind"], srv["addr"])
            seen.add(key)
            where = srv["addr"]
            if srv["up"]:
                bits = []
                if srv["models"] is not None:
                    bits.append(plural(srv["models"], "model"))
                if srv["loaded"]:
                    shown = ", ".join(srv["loaded"][:3]) + (
                        f" +{len(srv['loaded']) - 3}" if len(srv["loaded"]) > 3 else ""
                    )
                    bits.append(f"loaded: {shown}")
                detail = " · ".join(
                    x
                    for x in (
                        f"{SERVER_KINDS.get(srv['kind'], srv['kind'])} at {srv['url']}",
                        f"version {srv['version']}" if srv["version"] else "",
                        f"{srv['ms']} ms",
                        srv["note"],
                    )
                    if x
                )
                text = f"{srv['name']} ({where}): up" + (f" · {' · '.join(bits)}" if bits else "")
                lines.append(Line(text, "good", detail, item=key))
            else:
                lines.append(Line(f"{srv['name']} ({where}): {srv['error']}", "warn", srv["url"], item=key))
        for key in sorted(self.found()):
            if key.startswith(items.SERVER_PREFIX) and key not in seen:
                kind, _, addr = key.removeprefix(items.SERVER_PREFIX).partition("@")
                if self.cfg.scan_local and addr.startswith("127.0.0.1:"):
                    name = SERVER_KINDS.get(kind, kind)
                    lines.append(Line(f"{name} ({addr}): not running", "quiet", "Found here before.", item=key))
        return lines

    def best_now(self) -> Line | None:
        """The model answering best through the proxy in the last hour (from the usage log)."""
        pr = self.get("proxy_routes")
        if pr.ok and pr.data.get("routes") and not pr.data.get("using"):
            return None  # the proxy line above already says it cannot be reached
        best = self.fm()["best"]
        if not best:
            return None
        name, why = best
        return Line(f"Best now: {name}", "best", why, item="free_models")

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
        """Today's proxy use (usage.summary) plus calls this month per provider."""
        if self._fm is None:
            rows, note = self.usage_rows()
            self._fm = usage.summary(rows, self.now, self.cfg)
            self._fm["note"] = note
            local = self.get("usage_log")
            local_rows = list(local.data.get("rows", [])) if local.ok else []
            server = usage.server_month((self.forge_info() or {}).get("month"), self.cfg)
            if server is None:  # no month count from the server: what the logs here hold
                month = usage.month_counts(rows, self.now, self.cfg)
            else:
                month = server + usage.month_counts(local_rows, self.now, self.cfg)
            self._fm["month"] = dict(month)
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
        """Usage lines from the proxy log: per model (item free_models), per provider (provider:<id>), totals."""
        fm = self.fm()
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
            lines.append(Line(f"{n} · {plural(d['n'], 'call')}", lvl, " · ".join(bits), item="free_models"))
        if not fm["per"] and self.usage_present():
            lines.append(Line("No calls through the proxy yet today", "quiet", fm["note"], item="free_models"))
        elif fm["per"] and fm["note"]:
            lines.append(Line("Server calls may be missing", "quiet", fm["note"], item="free_models"))
        lines += self.provider_lines()
        if fm["refused"]:
            recent = self.now - fm["refused_last"] < 1800
            lines.append(
                Line(
                    f"Refused requests: {fm['refused']}",
                    "warn" if recent else "quiet",
                    "The proxy turned these away before any model ran (usually a wrong or missing key); "
                    f"last {ago(self.now - fm['refused_last'])}. If you did not cause it, check who has the proxy key.",
                    item="free_models",
                )
            )
        if fm["tok_in"] or fm["tok_out"] or fm["cache_hits"]:
            lines.append(
                Line(
                    f"Proxy today: {fm['tok_in'] + fm['tok_out']:,} tokens",
                    "quiet",
                    f"{fm['tok_in']:,} in · {fm['tok_out']:,} out"
                    + (f" · {fm['cache_hits']} answered from cache" if fm["cache_hits"] else "")
                    + (f" · {fm['other_fails']} other failed call(s)" if fm["other_fails"] else ""),
                    item="free_models",
                )
            )
        return lines

    def usage_present(self) -> bool:
        """A usage log exists here or comes from the home server (else there is nothing to say about calls)."""
        local = self.get("usage_log")
        return bool((local.ok and local.data.get("present")) or check_value("proxy_log", self.cfg.forge.proxy_log))

    def provider_lines(self) -> list[Line]:
        """One line per provider seen today (or with a month cap and calls this month), busiest first."""
        fm = self.fm()
        provs: dict[str, dict[str, Any]] = dict(fm["providers"])
        for pid, n in fm["month"].items():
            cfg = self.provider_cfg(pid)
            if n and cfg and cfg.per_month and pid not in provs:
                provs[pid] = {"n": 0, "min": 0, "busy_today": 0, "busy_5m": 0, "fails": 0, "left": None, "tok": None}
        lines = []
        for pid, d in provs.items():
            lines.append(self.provider_line(pid, d, fm["month"].get(pid, 0)))
        return lines

    def provider_line(self, pid: str, d: dict[str, Any], month: int) -> Line:
        cfg = self.provider_cfg(pid) or Provider(pid)
        name = usage.provider_name(pid, self.cfg)
        detail = [f"{plural(d['n'], 'call')} today"]
        if d["busy_today"]:
            detail.append(f"said busy {d['busy_today']}x today and another model answered")
        if d["fails"]:
            detail.append(f"{d['fails']} failed")
        level: Level = "plain" if d["n"] else "quiet"
        meter = None
        low = False
        if cfg.per_minute:
            cap = cfg.per_minute
            text = f"{name}: {d['min']} / ~{cap} this minute"
            if d["min"] >= cap:
                level = "bad"
            elif d["min"] >= cap * 0.75:
                level = "warn"
            meter = min(100, round(100 * d["min"] / cap)) if d["min"] else None
        elif d["left"] is not None:
            left = int(d["left"])
            text = f"{name}: {left:,} requests left today"
            low = left < cfg.low_left
            level = "warn" if low else "plain"
        elif cfg.per_month:
            text = f"{name}: {month:,} / {cfg.per_month:,} calls this month"
        else:
            text = f"{name}: {plural(d['n'], 'call')} today"
        if d["left"] is not None and not text.endswith("requests left today"):
            detail.append(f"{int(d['left']):,} requests left today")
        if d["tok"] is not None:
            detail.append(f"{int(d['tok']):,} tokens left (from its rate-limit headers)")
        if cfg.per_month:
            share = month / cfg.per_month
            if share >= 0.9:
                level = "bad"
            elif share >= 0.75 and level not in ("bad",):
                level = "warn"
            low = low or share >= 0.75
            if not text.endswith("this month"):
                detail.append(f"{month:,} / {cfg.per_month:,} calls this month")
        if cfg.note:
            detail.append(cfg.note)
        return Line(text, level, " · ".join(detail), meter=meter, low=low, item=items.provider_key(pid))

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

    def balance_lines(self) -> list[Line]:
        lines = []
        b = self.get("balances")
        if not b.ok:  # every balance named in Settings or found before says why it is unknown
            kinds = dict.fromkeys(x.kind for x in self.cfg.balances)
            kinds |= dict.fromkeys(
                k.removeprefix(items.BALANCE_PREFIX) for k in sorted(self.found()) if k.startswith(items.BALANCE_PREFIX)
            )
            return [Line(f"Balances: unknown ({b.error})", "quiet", item=items.balance_key(k)) for k in kinds]
        for x in self.balances():
            key = items.balance_key(x["kind"])
            if not x["ok"]:
                lines.append(Line(f"{x['name']} balance: unknown", "quiet", x["error"], item=key))
                continue
            bal, cur, low = x["balance"], x["currency"], x["low"]
            act = Action("url", x["top_up"], label="Top up") if x["top_up"] else None
            lines.append(
                Line(
                    f"{x['name']}: {money.amount(bal, cur)} left",
                    "warn" if bal < low else "good",
                    f"{money.amount(x['spent'], cur)} spent today (from the balance change, exact). "
                    f"Alerts under {money.amount(low, cur)}.",
                    act,
                    low=bal < low,
                    item=key,
                )
            )
        return lines

    def usage(self) -> Section:
        lines = tag("claude_plan", self.plan_lines())
        lines += self.model_lines()
        lines += tag("opencode", self.opencode_usage_lines())
        lines += self.balance_lines()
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
        elif cs.data.get("sessions") is None:  # no sessions folder: only the running programs are known
            n = int(cs.data.get("running") or 0)
            lines.append(
                Line(
                    f"Claude Code: {n} running" if n else "Claude Code: not running",
                    "good" if n else "quiet",
                    f"Session details come from {cs.data.get('folder', '~/.claude')}/sessions, which this Claude Code "
                    "does not write; running programs are counted instead.",
                )
            )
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
        app = cs.data.get("app") if cs.ok else None
        if app and app.get("installed"):
            lines.append(
                Line(
                    "Claude app: open" if app.get("running") else "Claude app: not open",
                    "plain" if app.get("running") else "quiet",
                    app.get("path", ""),
                    Action("claude_app", label="Open"),
                )
            )
        n_app = len(lines)
        oc = self.get("opencode")
        if not oc.ok:
            lines.append(Line(f"OpenCode: unknown ({oc.error})", "quiet"))
        elif not oc.data.get("installed"):
            lines.append(Line("OpenCode: not installed", "quiet"))
        elif not oc.data.get("running"):
            how = (
                "Open the OpenCode app, or start the service with: opencode service start"
                if oc.data.get("app")
                else "Start it with: opencode service start"
            )
            if not oc.data.get("cli"):
                how = "The OpenCode app is installed but its command-line program was not found."
            lines.append(Line("OpenCode: service not running", "quiet", how, Action("opencode_app")))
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
            + ["claude_app"] * (n_app - n_claude)
            + ["opencode"] * (n_opencode - n_app)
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
            app = t.get("app") or ""
            where = (
                t["path"]
                or app
                or (
                    f"its data is in {t['data']}; the program is not in a folder EG Bar knows (it shows when it runs)"
                    if t.get("data")
                    else "not found on this computer"
                )
            )
            if n or t.get("app_open"):
                bits = [f"{n} running"] if n else []
                if t.get("app_open"):
                    bits.append("app open")
                text, level = f"{t['name']}: {' · '.join(bits)}", "good"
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
            line = Line("Tailscale: off", "warn", f"Off: {self.server} and its proxy only work on the home network.")
        else:
            line = Line("Tailscale: not installed", "quiet")
        return Section("this_computer", "This computer", tag("tailscale", [line]))

    def title_part(self, part: str, plan: dict[str, Any]) -> str:
        """One piece of the menu bar title (Settings > Menu bar); "" when it has nothing to say or is hidden."""
        if part == "claude_plan":
            return f"C {plan['five_hour']}%" if "five_hour" in plan else ""
        if part == "calls":
            if not (self.usage_present() and (self.shown("free_models") or self.shown("proxy"))):
                return ""
            return f"AI {self.fm()['total']}"
        if part.startswith(items.PROVIDER_PREFIX):
            pid = part.removeprefix(items.PROVIDER_PREFIX)
            if not self.shown(part):
                return ""
            d = self.fm()["providers"].get(pid)
            return f"{usage.provider_short(pid, self.cfg)} {d['n'] if d else 0}"
        if part.startswith(items.BALANCE_PREFIX):
            kind = part.removeprefix(items.BALANCE_PREFIX)
            x = next((x for x in self.balances() if x["kind"] == kind and x["ok"]), None)
            return money.amount(x["balance"], x["currency"]) if x and self.shown(part) else ""
        return ""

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

    cp = b.get("claude_plan")
    plan = cp.data.get("plan", {}) if cp.ok else {}
    age = cp.data.get("age") if cp.ok else None
    fresh = age is not None and age < STALE_PLAN_S and b.shown("claude_plan")
    try:
        title = " · ".join(t for part in cfg.title if (t := b.title_part(part, plan if fresh else {}))) or "EG"
    except Exception:  # bad data must not cost the menu bar its title
        title = "EG"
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
                *(
                    Link(f"{x['name']} top-up", x["top_up"])
                    for x in b.balances()
                    if x["top_up"] and b.shown(items.balance_key(x["kind"]))
                ),
            )
            if link.url  # server links only once set up in Settings
        ],
        update=update,
        notices=notices,
        items=views,
    )
