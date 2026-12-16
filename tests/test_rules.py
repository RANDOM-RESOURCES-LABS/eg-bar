"""Problems, levels, grace, events and the 'one source fails alone' promise."""

from __future__ import annotations

import time

from egbar import rules
from egbar.config import Config, Provider
from egbar.model import SourceResult
from egbar.state import State
from tests.conftest import all_text, balance, forge_cfg, forge_info, healthy_results, ok


def build(results: dict[str, SourceResult], state: State, cfg: Config | None = None) -> rules.Status:
    return rules.build(results, state, cfg or forge_cfg())


def texts(status: rules.Status) -> list[str]:
    return [p.text for p in status.problems]


def test_healthy_has_no_problems_and_a_title(state: State) -> None:
    s = build(healthy_results(), state)
    assert s.problems == [] and s.forge_up
    assert s.title == "C 30% · AI 0"
    assert s.level == "good"
    assert [x.key for x in s.sections] == ["proxies", "usage", "harnesses", "forge", "this_computer"]


def test_forge_off_gives_one_problem_with_tailscale_hint(state: State) -> None:
    r = healthy_results()
    r["forge"] = SourceResult.fail("forge", "Test server is off or unreachable", rows=[], rows_at=None)
    r["proxy_routes"] = ok("proxy_routes", routes=[], using=None)
    r["tailscale"] = ok("tailscale", state="off")
    s = build(r, state)
    assert texts(s) == ["Test server is off or unreachable"]
    assert "Turn Tailscale on" in s.problems[0].fix
    assert not s.forge_up and s.level == "bad"


def test_slow_but_serving_grace_for_three_checks(state: State) -> None:
    for i in range(3):
        r = healthy_results()
        r["forge"] = SourceResult.fail("forge", "Test server did not answer ssh in time (busy or off)", rows=[])
        r["forge"].checked_at = 1000.0 + i  # a new check each time
        s = build(r, state)
        if i < 2:
            assert texts(s) == [], f"check {i + 1} should be grace"
            forge = next(x for x in s.sections if x.key == "forge")
            assert forge.lines[0].level == "warn"
        else:
            assert texts(s) == ["Test server did not answer ssh in time (busy or off)"]


def test_grace_counts_checks_not_screen_updates(state: State) -> None:
    s = None
    r = healthy_results()
    r["forge"] = SourceResult.fail("forge", "Test server did not answer ssh in time (busy or off)", rows=[])
    r["forge"].checked_at = 5.0
    for _ in range(5):  # same check shown five times: still the first miss
        s = build(r, state)
    assert s is not None and texts(s) == []


def test_server_side_problems(state: State) -> None:
    r = healthy_results()
    r["forge"] = ok(
        "forge",
        info=forge_info(proxy="unhealthy", ctrl="not answering", backup="failed", disk=91, ram_gb="0.4"),
        rows=[],
    )
    s = build(r, state)
    assert texts(s) == [
        "AI proxy is unhealthy",
        "Control panel is not answering",
        "Last backup or backup copy failed",
        "Disk 91% full",
        "Only 0.4 GB memory free",
    ]
    assert all(p.fix.startswith("ssh forge-test ") for p in s.problems)


def test_restart_alert_only_when_the_count_goes_up(state: State) -> None:
    r = healthy_results()
    r["forge"] = ok("forge", info=forge_info(restarts=2), rows=[])
    r["forge"].checked_at = 1.0
    assert texts(build(r, state)) == []  # first sight: no history yet
    r["forge"] = ok("forge", info=forge_info(restarts=3), rows=[])
    r["forge"].checked_at = 2.0
    assert texts(build(r, state)) == ["AI proxy restarted since the last check"]
    r["forge"] = ok("forge", info=forge_info(restarts=3), rows=[])
    r["forge"].checked_at = 3.0
    assert texts(build(r, state)) == []


def test_proxy_unreachable_from_here_after_two_misses(state: State) -> None:
    s = None
    for i in range(2):
        r = healthy_results()
        down = [{"name": "tunnel", "addr": "127.0.0.1:14000", "up": False, "ms": None, "error": "refused"}]
        r["proxy_routes"] = ok("proxy_routes", routes=down, using=None)  # set up, nothing answers
        r["proxy_routes"].checked_at = 10.0 + i
        s = build(r, state)
    assert s is not None
    assert texts(s) == ["Proxy is up on the server but this computer cannot reach port 4000"]


def notices(status: rules.Status) -> list[str]:
    return [n.text for n in status.notices]


def with_balance(bal: str) -> dict[str, SourceResult]:
    r = healthy_results()
    r["balances"] = ok("balances", balances=[balance("deepseek", bal)])
    return r


def test_deepseek_low_is_a_notice_not_a_problem(state: State) -> None:
    s = build(with_balance("0.49"), state)
    assert notices(s) == ["DeepSeek balance low: $0.49"]
    assert s.problems == [] and s.level != "bad" and s.events == []  # the menu bar does not turn red
    n = s.notices[0]
    assert n.key == "deepseek_low" and n.action is not None and n.action.label == "Top up"
    assert notices(build(with_balance("0.50"), state)) == []  # exactly at the line is not low


def test_deepseek_empty_has_its_own_key(state: State) -> None:
    s = build(with_balance("0.00"), state)
    assert [(n.key, n.text) for n in s.notices] == [("deepseek_empty", "DeepSeek balance empty: $0.00")]
    assert s.problems == []


def test_dismiss_lasts_until_the_condition_clears(state: State) -> None:
    assert notices(build(with_balance("0.40"), state))
    rules.dismiss(state, "deepseek_low")
    assert notices(build(with_balance("0.40"), state)) == []
    assert notices(build(with_balance("0.30"), state)) == []  # still low: stays hidden
    assert notices(build(with_balance("5.00"), state)) == []  # topped up: forgotten
    assert state.get("dismissed") == []
    assert notices(build(with_balance("0.20"), state)) == ["DeepSeek balance low: $0.20"]  # low again: back


def test_dismissing_low_still_shows_empty(state: State) -> None:
    build(with_balance("0.40"), state)
    rules.dismiss(state, "deepseek_low")
    assert notices(build(with_balance("0.00"), state)) == ["DeepSeek balance empty: $0.00"]
    rules.dismiss(state, "deepseek_empty")
    assert notices(build(with_balance("0.00"), state)) == []


def test_dismissed_survives_a_restart(state: State) -> None:
    build(with_balance("0.40"), state)
    rules.dismiss(state, "deepseek_low")
    again = State(state.path)
    assert notices(build(with_balance("0.40"), again)) == []


def test_unknown_balance_gives_no_notice(state: State) -> None:
    r = healthy_results()
    r["balances"] = ok("balances", balances=[balance("deepseek", "0", ok=False, error="key missing", key_missing=True)])
    s = build(r, state)
    assert s.notices == [] and s.problems == []


def test_low_lines_carry_the_coins(state: State) -> None:
    now = time.time()
    r = with_balance("0.10")
    r["usage_log"] = ok(
        "usage_log",
        rows=[
            {"ts": now, "model": "openai/gpt-oss-120b", "provider": "groq", "ok": True, "rl_req": 40, "rl_tok": 900},
            {"ts": now, "model": "gpt-oss-120b", "provider": "cerebras", "ok": True, "rl_req": 9, "rl_tok": 500},
        ],
        present=True,
    )
    cfg = forge_cfg()
    cfg.providers = [Provider("cohere", per_month=1000)]
    r["forge"] = ok("forge", info=forge_info(month={"cohere\trerank-v5\tcohere-rerank": 800}), rows=[], rows_at=None)
    s = build(r, state, cfg)
    lines = {line.text.split(":")[0]: line for sec in s.sections for line in sec.lines}
    for name in ("DeepSeek", "Groq", "Cerebras", "Cohere"):
        assert lines[name].low, name
    assert lines["DeepSeek"].level == "warn"
    healthy = {
        line.text.split(":")[0]: line for sec in build(healthy_results(), state, cfg).sections for line in sec.lines
    }
    assert not healthy["DeepSeek"].low and not healthy["Cohere"].low


def test_events_start_and_clear(state: State) -> None:
    r = healthy_results()
    r["forge"] = ok("forge", info=forge_info(disk=95), rows=[], rows_at=None)
    s = build(r, state)
    assert [(e.kind, e.text) for e in s.events] == [("started", "Disk 95% full")]
    s = build(healthy_results(), state)
    assert [e.kind for e in s.events] == ["cleared", "started"]


def test_each_source_failing_alone_shows_unknown_with_its_reason(state: State) -> None:
    base = build(healthy_results(), state)
    for name in healthy_results():
        r = healthy_results()
        r[name] = SourceResult.fail(name, f"reason for {name}", rows=[])
        s = build(r, state)
        text = all_text(s)
        assert s.sections, name
        if name not in ("usage_log", "update_check", "opencode_usage", "model_servers"):  # no server found yet
            assert f"reason for {name}" in text, name
        # the other parts are still there
        assert len(s.sections) == len(base.sections), name


def test_found_balances_and_servers_say_why_when_their_check_fails(state: State) -> None:
    r = healthy_results()
    r["model_servers"] = ok(
        "model_servers",
        servers=[
            {
                "kind": "ollama",
                "addr": "127.0.0.1:11434",
                "name": "Ollama",
                "url": "http://127.0.0.1:11434",
                "up": True,
                "named": False,
                "models": 2,
                "loaded": [],
                "version": "",
                "ms": 3,
                "note": "",
                "error": "",
            }
        ],
    )
    build(r, state)  # both found once
    r["balances"] = SourceResult.fail("balances", "balance check crashed")
    r["model_servers"] = SourceResult.fail("model_servers", "server check crashed")
    text = all_text(build(r, state))
    assert "Balances: unknown (balance check crashed)" in text
    assert "Model servers: unknown (server check crashed)" in text
    fresh = State(state.path.with_name("other.json"))  # never found: nothing to say
    assert "Model servers: unknown" not in all_text(build(r, fresh))


def test_bad_data_in_one_section_does_not_break_the_rest(state: State) -> None:
    r = healthy_results()
    r["agent_deck"] = ok("agent_deck", installed=True, counts=None, sessions="garbage")
    s = build(r, state)
    harn = next(x for x in s.sections if x.key == "harnesses")
    assert "unknown" in harn.lines[0].text
    assert any(x.key == "forge" and x.lines[0].text.startswith("AI proxy") for x in s.sections)


def test_stale_claude_plan_drops_from_title(state: State) -> None:
    r = healthy_results()
    r["claude_plan"] = ok("claude_plan", plan={"five_hour": 90}, age=7 * 3600.0)
    s = build(r, state)
    assert s.title == "AI 0" and s.level == "good"


def test_harness_clicks(state: State) -> None:
    r = healthy_results()
    r["claude_sessions"] = ok(
        "claude_sessions",
        installed=True,
        sessions=[
            {
                "pid": 1,
                "id": "a",
                "name": "app",
                "cwd": "/x",
                "status": "busy",
                "kind": "",
                "desktop": True,
                "updated": 1,
            },
            {
                "pid": 2,
                "id": "1a5b",
                "name": "deck",
                "cwd": "/y",
                "status": "idle",
                "kind": "",
                "desktop": False,
                "updated": 1,
            },
            {
                "pid": 3,
                "id": "c",
                "name": "term",
                "cwd": "/z",
                "status": "idle",
                "kind": "",
                "desktop": False,
                "updated": 1,
            },
        ],
    )
    r["agent_deck"] = ok(
        "agent_deck",
        installed=True,
        counts={"running": 1},
        sessions=[
            {
                "id": "deck1",
                "title": "t",
                "cwd": "/y",
                "tool": "claude",
                "status": "running",
                "claude_session_id": "1a5b",
                "last": "",
            }
        ],
    )
    s = build(r, state)
    harn = next(x for x in s.sections if x.key == "harnesses")
    acts = {ln.text.strip(): ln.action for ln in harn.lines if ln.action}
    assert acts["app · busy"].kind == "claude_app"
    assert acts["deck · idle"].kind == "agent_deck" and acts["deck · idle"].target == "deck1"
    assert acts["term · idle"].kind == "terminal" and acts["term · idle"].cwd == "/z"


def test_items_can_be_turned_off_and_empty_sections_go(state: State) -> None:
    cfg = Config()
    usage_items = [i.key for i in rules.items.ITEMS if i.section == "usage"]
    cfg.show = dict.fromkeys(usage_items, False) | {"events": False, "balance:deepseek": False}
    s = build(healthy_results(), state, cfg)
    assert "usage" not in [x.key for x in s.sections]
    assert "proxies" in [x.key for x in s.sections]  # positive control


def test_update_available(state: State) -> None:
    r = healthy_results()
    r["update_check"] = ok("update_check", latest="v2.1.0", newer=True, assets={})
    s = build(r, state)
    assert s.update is not None and s.update.target == "v2.1.0"


def test_now_is_used_for_age(state: State) -> None:
    s = rules.build(healthy_results(), state, Config(), now=time.time())
    assert s.ts > 0


def test_plan_is_one_line_with_a_meter_and_quiet_when_stale(state: State) -> None:
    r = healthy_results()
    r["claude_plan"] = ok("claude_plan", plan={"five_hour": 72, "seven_day": 41}, age=60.0)
    usage = next(x for x in build(r, state).sections if x.key == "usage")
    plan = usage.lines[0]
    assert plan.text == "Claude plan · 5 h 72% · week 41%" and plan.meter == 72 and plan.level == "warn"
    r["claude_plan"] = ok("claude_plan", plan={"five_hour": 72}, age=3 * 86400.0)
    plan = next(x for x in build(r, state).sections if x.key == "usage").lines[0]
    assert plan.text == "Claude plan · last seen 3 d ago" and plan.level == "quiet" and plan.meter is None


def test_idle_counters_are_left_out(state: State) -> None:
    state.set("found", ["free_models"])  # free models were seen before; none called yet today
    usage = next(x for x in build(healthy_results(), state).sections if x.key == "usage")
    text = [ln.text for ln in usage.lines]
    assert not any(t.startswith(("Groq:", "Proxy today:")) for t in text)
    assert "No calls through the proxy yet today" in text  # positive control: the quiet summary is there


def test_forge_reason_is_not_repeated(state: State) -> None:
    r = healthy_results()
    r["forge"] = SourceResult.fail("forge", "Test server is off or unreachable", rows=[])
    r["proxy_routes"] = ok("proxy_routes", routes=[], using=None)  # no grace: nothing is serving
    s = build(r, state)
    harn = next(x for x in s.sections if x.key == "harnesses")
    assert harn.lines[-1].text == "Test server: is off or unreachable"
    forge = next(x for x in s.sections if x.key == "forge")
    assert forge.lines[0].text == "No health data: is off or unreachable"


def test_sub_lines_are_marked(state: State) -> None:
    proxies = next(x for x in build(healthy_results(), state).sections if x.key == "proxies")
    assert [ln.sub for ln in proxies.lines[:2]] == [False, True]
