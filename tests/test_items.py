"""What shows: items found, the Found card (Show / Not now / Don't show again), first-start setup, Settings switches,
your own harnesses by program name, and dragging the panel off the menu bar."""

from __future__ import annotations

import time

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QPushButton, QWidget

from egbar import config, procs, rules
from egbar.config import Config, Harness
from egbar.model import SourceResult
from egbar.sources import Context, clis
from egbar.state import State
from egbar.ui import settings as settings_ui
from egbar.ui.panel import Panel
from egbar.ui.setup import SetupDialog
from tests.conftest import balance, forge_cfg, forge_info, healthy_results, ok


def with_tool(installed: bool = True, running: int = 0, program: str = "random", custom: bool = True):
    r = healthy_results()
    r["clis"] = ok(
        "clis",
        tools=[
            {
                "program": program,
                "name": "Random",
                "custom": custom,
                "installed": installed,
                "path": f"/usr/local/bin/{program}" if installed else "",
                "running": running,
            }
        ],
    )
    return r


def view(status: rules.Status, key: str):
    return next(i for i in status.items if i.key == key)


def lines(status: rules.Status) -> list[str]:
    return [ln.text for sec in status.sections for ln in sec.lines]


def done() -> Config:
    cfg = forge_cfg()
    cfg.setup_done = True
    return cfg


# ---------- rules ----------
def test_before_setup_found_items_show_and_nothing_asks(state: State) -> None:
    s = rules.build(with_tool(running=2), state, forge_cfg())
    v = view(s, "cli:random")
    assert v.found and v.shown and not v.asking
    assert "Random: 2 running" in lines(s)


def test_after_setup_a_new_find_shows_and_asks(state: State) -> None:
    s = rules.build(with_tool(), state, done())
    v = view(s, "cli:random")
    assert v.asking and v.shown
    assert "Random: not running" in lines(s)


def test_never_found_items_stay_out_of_sight(state: State) -> None:
    s = rules.build(healthy_results(), state, done())
    v = view(s, "agent_deck")  # healthy fixture: not installed
    assert not v.found and not v.shown and not v.asking
    assert not any(t.startswith("Agent Deck") for t in lines(s))


def test_show_and_dont_show_again_are_kept(state: State) -> None:
    cfg = done()
    cfg.show["cli:random"] = False
    s = rules.build(with_tool(running=1), state, cfg)
    assert not view(s, "cli:random").asking and "Random: 1 running" not in lines(s)
    cfg.show["cli:random"] = True
    s = rules.build(with_tool(running=1), state, cfg)
    assert "Random: 1 running" in lines(s)


def test_not_now_hides_for_a_week_then_asks_again(state: State) -> None:
    now = time.time()
    rules.put_off(state, "cli:random", now=now)
    s = rules.build(with_tool(), state, done(), now=now + 3600)
    v = view(s, "cli:random")
    assert not v.shown and not v.asking
    s = rules.build(with_tool(), state, done(), now=now + rules.LATER_S + 1)
    assert view(s, "cli:random").asking


def test_found_is_remembered_when_a_tool_goes_away(state: State) -> None:
    cfg = done()
    cfg.show["cli:random"] = True
    rules.build(with_tool(), state, cfg)
    s = rules.build(with_tool(installed=False), state, cfg)
    assert view(s, "cli:random").found
    assert "Random: not installed" in lines(s)


def test_a_failing_source_counts_as_found_so_its_trouble_shows(state: State) -> None:
    r = healthy_results()
    r["forge"] = SourceResult.fail("forge", "Test server is off or unreachable", rows=[])
    r["proxy_routes"] = ok("proxy_routes", routes=[], using=None)
    s = rules.build(r, state, done())
    assert view(s, "forge").found and s.problems


def test_hidden_item_hides_its_problem_and_event(state: State) -> None:
    r = healthy_results()
    r["forge"] = SourceResult.fail("forge", "Test server is off or unreachable", rows=[])
    r["proxy_routes"] = ok("proxy_routes", routes=[], using=None)
    cfg = done()
    cfg.show["forge"] = False
    s = rules.build(r, state, cfg)
    assert s.problems == [] and s.level != "bad" and s.events == []
    assert not any(t.startswith("Test server") for t in lines(s))


def test_title_follows_what_shows(state: State) -> None:
    cfg = done()
    cfg.show["claude_plan"] = False
    assert not rules.build(healthy_results(), state, cfg).title.startswith("C ")


def test_missing_key_is_not_found(state: State) -> None:
    r = healthy_results()
    missing = "key missing: put it in ~/.config/egbar/keys/deepseek.key"
    r["balances"] = ok("balances", balances=[balance("deepseek", "0", ok=False, error=missing, key_missing=True)])
    s = rules.build(r, State(), done())
    assert not any(i.key == "balance:deepseek" and i.found for i in s.items)
    r["balances"] = ok("balances", balances=[balance("deepseek", "0", ok=False, error="could not reach DeepSeek")])
    assert view(rules.build(r, State(), done()), "balance:deepseek").found  # there but failing: found


# ---------- the clis source ----------
@pytest.mark.parametrize(
    ("name", "cmdline", "expect"),
    [
        ("random", ["/usr/local/bin/random"], "random"),
        ("node", ["node", "/usr/local/lib/node_modules/x/bin/gemini.js", "--yolo"], "gemini"),
        ("python3.13", ["python3.13", "/home/u/.local/bin/aider"], "aider"),
        ("codex.exe", [r"C:\tools\codex.exe"], "codex"),
    ],
)
def test_program_names_match(name: str, cmdline: list[str], expect: str) -> None:
    assert expect in clis.program_of(name, cmdline)


def test_interpreter_flags_are_not_taken_for_the_script() -> None:
    assert "-m" not in clis.program_of("python3", ["python3", "-m", "http.server"])


def test_own_harness_is_watched(ctx: Context, make_tool, monkeypatch: pytest.MonkeyPatch) -> None:
    make_tool("random", "pass")  # random.cmd on Windows, an executable script elsewhere
    ctx.config.harnesses = [Harness("Random", "random")]
    me = procs.Proc(1, "random", "/usr/local/bin/random", ("/usr/local/bin/random",))
    other = procs.Proc(2, "zsh", "/bin/zsh", ("-zsh",))
    monkeypatch.setattr(procs, "processes", lambda: [me, other, me, me])
    r = clis.check(ctx)
    me = next(t for t in r.data["tools"] if t["program"] == "random")
    assert me["installed"] and me["running"] == 3 and me["custom"] and me["name"] == "Random"


# ---------- screens ----------
def test_found_card_buttons_send_the_choice(qtbot, state: State) -> None:
    panel = Panel(popup=False)
    qtbot.addWidget(panel)
    cfg = done()
    cfg.show = {i.key: True for i in rules.items.ITEMS} | {"balance:deepseek": True}  # all decided but the harness
    panel.set_status(rules.build(with_tool(), state, cfg), stale=False, busy=False)
    assert panel.content is not None
    buttons = {b.text(): b for b in panel.content.findChildren(QPushButton)}
    assert {"Show", "Not now", "Don't show again"} <= set(buttons)
    for label, choice in (("Show", "show"), ("Not now", "later"), ("Don't show again", "never")):
        with qtbot.waitSignal(panel.choice_requested) as sig:
            buttons[label].click()
        assert sig.args == ["cli:random", choice]


def test_found_card_asks_two_at_a_time_and_points_to_settings(qtbot, state: State) -> None:
    panel = Panel(popup=False)
    qtbot.addWidget(panel)
    s = rules.build(with_tool(), state, done())  # nothing decided yet: many asks at once
    assert sum(i.asking for i in s.items) > 2
    panel.set_status(s, stale=False, busy=False)
    assert panel.content is not None
    buttons = [b.text() for b in panel.content.findChildren(QPushButton)]
    assert buttons.count("Show") == 2 and "Choose in Settings" in buttons


def test_setup_lists_found_ticked_and_saves_choices(qtbot, state: State) -> None:
    s = rules.build(with_tool(), state, forge_cfg())
    dlg = SetupDialog(s.items)
    qtbot.addWidget(dlg)
    assert dlg.boxes["cli:random"].isChecked() and "agent_deck" not in dlg.boxes  # not found: greyed list only
    dlg.boxes["cli:random"].setChecked(False)
    dlg._save()
    assert dlg.choices["cli:random"] is False and dlg.choices["proxy"] is True


def test_settings_keeps_untouched_new_finds_undecided(qtbot, state: State) -> None:
    cfg = done()
    s = rules.build(with_tool(), state, cfg)
    d = settings_ui.SettingsDialog(cfg, s.items)
    qtbot.addWidget(d)
    d.shows["tailscale"][0].setChecked(False)
    c = d.collect()
    assert c.show == {"tailscale": False}  # random untouched: the Found card still asks


def test_settings_own_harness_rows_and_checks(qtbot) -> None:
    d = settings_ui.SettingsDialog(Config())
    qtbot.addWidget(d)
    d._add_harness("Random", "random")
    d._add_harness("Twice", "random")
    c = d.collect()
    assert [h.program for h in c.harnesses] == ["random", "random"]
    assert "twice" in settings_ui.validate(c)
    d._remove_harness(d.harness_rows[1][0])
    d._add_harness("Bad", "rm -rf /")
    assert "program" in settings_ui.validate(d.collect())
    d._remove_harness(d.harness_rows[1][0])
    c = d.collect()
    assert settings_ui.validate(c) == "" and c.harnesses == [Harness("Random", "random")]
    config.save(c)
    assert config.load()[0].harnesses == [Harness("Random", "random")]


def test_dragging_the_header_detaches_the_panel(qtbot, state: State) -> None:
    panel = Panel(popup=True)
    qtbot.addWidget(panel)
    panel.set_status(rules.build(healthy_results(), state, forge_cfg()), stale=False, busy=False)
    panel.show()
    head = panel.findChild(QWidget, "head")
    assert head is not None
    start = panel.pos()
    QTest.mousePress(head, Qt.MouseButton.LeftButton, pos=QPoint(20, 10))
    QTest.mouseMove(head, QPoint(80, 60))
    QTest.mouseRelease(head, Qt.MouseButton.LeftButton, pos=QPoint(80, 60))
    assert panel.detached and panel.isVisible() and panel.pos() != start
    assert bool(panel.windowFlags() & Qt.WindowType.Tool)
    panel.close_if_popup()
    assert panel.isVisible()  # a dragged-off window stays after opening something
    panel.attach()
    assert not panel.detached and bool(panel.windowFlags() & Qt.WindowType.Popup)


def test_a_click_on_the_header_does_not_detach(qtbot, state: State) -> None:
    panel = Panel(popup=True)
    qtbot.addWidget(panel)
    panel.set_status(rules.build(healthy_results(), state, forge_cfg()), stale=False, busy=False)
    panel.show()
    head = panel.findChild(QWidget, "head")
    assert head is not None
    QTest.mouseClick(head, Qt.MouseButton.LeftButton, pos=QPoint(20, 10))
    assert not panel.detached


# ---------- nothing personal built in ----------
def test_shipped_defaults_hold_nothing_personal() -> None:
    from dataclasses import asdict

    f = asdict(Config().forge)
    assert f.pop("name") == "Home server" and all(v == "" for v in f.values())


def test_the_server_is_called_by_its_name_from_settings(state: State) -> None:
    r = healthy_results()
    r["forge"] = SourceResult.fail("forge", "Test server is off or unreachable", rows=[])
    r["proxy_routes"] = ok(
        "proxy_routes", routes=[{"name": "tunnel", "addr": "x", "up": False, "ms": None, "error": "x"}]
    )
    s = rules.build(r, state, done())
    assert s.problems[0].text == "Test server is off or unreachable"
    assert [x.title for x in s.sections if x.key == "forge"] == ["Test server"]
    assert view(s, "forge").name == "Test server"
    assert "Wake server" in s.problems[0].fix


def test_without_eg_forge_its_parts_stay_out_of_sight(state: State) -> None:
    r = healthy_results()
    r["forge"] = SourceResult("forge", True, {"set_up": False, "info": None, "rows": []})
    r["proxy_routes"] = ok("proxy_routes", routes=[], using=None)
    r["local_models"] = ok("local_models", routes=[], using=None)
    s = rules.build(r, state, Config())
    assert s.problems == [] and s.level != "bad"
    for key in ("forge", "proxy", "local_models"):
        assert not view(s, key).found
    assert not any(t.startswith(("Test server", "AI proxy", "Best now", "Local models")) for t in lines(s))
    assert [link.label for link in s.links] == ["DeepSeek top-up"]
    assert "AI" not in s.title  # no proxy: no call count in the menu bar


def test_sources_skip_what_is_not_set_up(ctx: Context) -> None:
    from egbar.sources import forge_ssh, proxy_routes

    ctx.config.forge = Config().forge
    assert proxy_routes.routes(ctx) == []
    r = forge_ssh.check(ctx)  # no ssh run at all
    assert r.ok and r.data["set_up"] is False and r.data["info"] is None


def test_settings_accept_empty_eg_forge_fields() -> None:
    assert settings_ui.validate(Config()) == ""
    c = Config()
    c.forge.lan_ip = "not an address"
    assert "address" in settings_ui.validate(c)


# ---------- one EG Bar on the computer ----------
def test_copy_kept_from_the_last_update_is_removed_at_start(isolated, monkeypatch: pytest.MonkeyPatch) -> None:
    from egbar import updater

    root = isolated / "EG Bar.app"
    (root / "Contents").mkdir(parents=True)
    previous = isolated / "EG Bar.app.previous"
    (previous / "Contents").mkdir(parents=True)
    monkeypatch.setattr(updater, "installed_root", lambda: root)
    assert updater.remove_previous() and not previous.exists() and root.exists()
    assert not updater.remove_previous()  # nothing left to remove


def test_source_run_removes_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    from egbar import updater

    monkeypatch.setattr(updater, "frozen", lambda: False)
    assert updater.installed_root() is None and not updater.remove_previous()


# ---------- the panel stays still under the mouse ----------
def test_panel_waits_while_hovered_and_skips_unchanged(qtbot, state: State, monkeypatch: pytest.MonkeyPatch) -> None:
    from dataclasses import replace

    from PySide6.QtCore import QEvent

    panel = Panel(popup=True)
    qtbot.addWidget(panel)
    first = rules.build(healthy_results(), state, forge_cfg())
    panel.set_status(first, stale=False, busy=False, force=True)
    panel.show()
    shown = panel.content
    panel.set_status(replace(first, ts=first.ts + 1), stale=False, busy=False)  # same screen, later second
    assert panel.content is shown and not panel._pending
    monkeypatch.setattr(panel, "_mouse_inside", lambda: True)
    changed = replace(first, title="C 99% · NV 5")
    panel.set_status(changed, stale=False, busy=False)
    assert panel.content is shown and panel._pending  # waits: nothing moves under the cursor
    panel.leaveEvent(QEvent(QEvent.Type.Leave))
    assert panel.content is not shown and not panel._pending
    again = panel.content
    panel.set_status(replace(changed, title="C 1% · NV 5"), stale=False, busy=False, force=True)
    assert panel.content is not again  # the owner asked (Refresh, a choice): shows at once


# ---------- the server check: only what the owner named, never anything unsafe ----------
def test_probe_gets_the_owners_names_quoted() -> None:
    from egbar.sources import forge_ssh

    f = forge_cfg().forge
    head = forge_ssh.probe_script(f).splitlines()[0]
    assert "PC=proxy-test;" in head and "BS=backup-test;" in head and "CH=http://127.0.0.1:9000/health;" in head
    f.panel_service = "x; rm -rf /"  # never reaches the server
    f.proxy_log = "../../etc/passwd"
    head = forge_ssh.probe_script(f).splitlines()[0]
    assert "CS='';" in head and "PL='';" in head and "rm -rf" not in head


def test_empty_checks_show_only_disk_and_memory(state: State) -> None:
    cfg = done()
    for name in ("proxy_container", "panel_service", "backup_service", "copy_service"):
        setattr(cfg.forge, name, "")
    info = forge_info(proxy="none", ctrl="", backup="", mirror="")
    r = healthy_results()
    r["forge"] = ok("forge", info=info, rows=[], rows_at=None)
    s = rules.build(r, state, cfg)
    forge = next(x for x in s.sections if x.key == "forge")
    assert [ln.text.split(":")[0] for ln in forge.lines] == ["12 containers running · disk 22% · 5.0 GB free"]
    assert s.problems == []


def test_settings_refuse_unsafe_check_names() -> None:
    c = forge_cfg()
    assert settings_ui.validate(c) == ""
    c.forge.backup_service = "backup; reboot"
    assert "Backup service" in settings_ui.validate(c)
