"""Panel, snapshot, tray icon, app menu, platform helpers, updater checks, CLI, version."""

from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

import pytest

from egbar import __version__, cli, platform, updater, wol
from egbar.config import Balance, Config, Provider, Server
from egbar.model import Action, Line
from egbar.platform import linux
from egbar.state import State
from egbar.ui import settings as settings_ui
from egbar.ui.panel import Panel
from egbar.ui.rows import Coins, LineRow
from egbar.ui.snapshot import render
from egbar.ui.theme import LIGHT
from egbar.ui.tray import draw_icon, icon_state
from tests.conftest import healthy_results

ROOT = Path(__file__).parent.parent


def status():
    from egbar import rules

    return rules.build(healthy_results(), State(), Config())


def low_status():
    from egbar import rules
    from tests.conftest import balance, ok

    r = healthy_results()
    r["balances"] = ok("balances", balances=[balance("deepseek", "0.12")])
    return rules.build(r, State(), Config())


def test_version_matches_pyproject() -> None:
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))
    assert meta["project"]["version"] == __version__


def test_panel_builds_and_snapshot_light_dark(qtbot, tmp_path: Path) -> None:
    p = Panel(popup=False, force_dark=False)
    qtbot.addWidget(p)
    p.set_status(status(), stale=False, busy=False)
    assert p.content is not None and p.height() > 200
    for dark in (False, True):
        out = tmp_path / f"s{dark}.png"
        assert render(status(), dark, str(out))
        assert out.stat().st_size > 5000


def test_panel_stale_and_error(qtbot) -> None:
    p = Panel(popup=False)
    qtbot.addWidget(p)
    p.set_status(None, stale=False, busy=True, error="Settings file could not be read")
    p.set_status(status(), stale=True, busy=False)


def test_row_unfolds_and_emits_action(qtbot) -> None:
    act = Action("url", "https://example.com")
    row = LineRow(Line("text", "good", "detail", act), LIGHT)
    qtbot.addWidget(row)
    assert not row.is_open()
    row.set_open(True)
    assert row.is_open()
    with qtbot.waitSignal(row.action) as sig:
        row.action.emit(act)
    assert sig.args == [act]


def test_tray_icon_states(qtbot) -> None:
    assert icon_state("bad", True) == "stale" and icon_state("warn", False) == "warn"
    assert not draw_icon("bad").isNull()


def test_app_menu_and_refresh_wired(qtbot, monkeypatch: pytest.MonkeyPatch) -> None:
    from egbar import app as app_mod

    monkeypatch.setattr(app_mod, "make_tray", lambda menu: None)
    monkeypatch.setattr(app_mod.QMessageBox, "information", lambda *a, **k: None)
    monkeypatch.setattr(app_mod.Collector, "refresh", lambda self, force=False, only=None: status())
    opened: list[int] = []
    monkeypatch.setattr(app_mod.SetupDialog, "exec", lambda self: opened.append(1) or 0)  # closed without Save
    bar = app_mod.EGBar(app_mod.QApplication.instance())  # type: ignore[arg-type]
    labels = [a.text() for a in bar.menu.actions()]
    assert labels == ["Refresh", "Open panel", "Wake server", "Settings", "Quit"]
    qtbot.waitUntil(lambda: bar.status is not None, timeout=5000)
    assert bar.status is not None and bar.status.title.startswith("C 30%")
    qtbot.waitUntil(lambda: bool(opened), timeout=5000)  # first start: the setup window opens
    assert not bar.cfg.setup_done  # closed without Save: asks again next start
    bar.timer.stop()
    bar.panel.close()


def test_safe_id_and_dir() -> None:
    assert platform.safe_id("ses_abc-1.2") == "ses_abc-1.2"
    for bad in ("x; rm -rf /", "a b", "", "$(id)"):
        with pytest.raises(platform.OpenFailed):
            platform.safe_id(bad)
    assert platform.safe_dir("/definitely/not/here") == str(Path.home())


def test_unknown_action_is_refused() -> None:
    with pytest.raises(platform.OpenFailed):
        platform.open_action(Action("url", "x"))


def test_linux_autostart_round_trip() -> None:
    argv = ["/opt/egbar/egbar"]
    assert not linux.autostart_enabled(argv)
    linux.set_autostart(True, argv)
    assert linux.autostart_enabled(argv)
    linux.set_autostart(False, argv)
    assert not linux.autostart_enabled(argv)


@pytest.mark.skipif(sys.platform != "darwin", reason="Mac LaunchAgent")
def test_mac_launch_agent_round_trip() -> None:
    from egbar.platform import mac

    argv = ["/Applications/EG Bar.app/Contents/MacOS/EGBar"]
    mac.set_autostart(True, argv)
    assert mac.autostart_enabled(argv)
    assert "another copy" in mac.autostart_note(["/other"])
    mac.set_autostart(False, ["/other"])  # not ours: left alone
    assert mac.autostart_enabled(argv)
    mac.set_autostart(False, argv)
    assert not mac.autostart_enabled(argv)
    assert mac._applescript_string('a"b\\c') == '"a\\"b\\\\c"'


def test_wol_packet() -> None:
    pkt = wol.magic_packet("02:00:00:00:00:01")
    assert len(pkt) == 102 and pkt[:6] == b"\xff" * 6
    with pytest.raises(ValueError, match="looks wrong"):
        wol.magic_packet("zz:zz")


def test_settings_validation() -> None:
    cfg = Config()
    assert settings_ui.validate(cfg) == ""
    cfg.balances = [Balance("deepseek", low="lots")]
    assert "DeepSeek: the low balance" in settings_ui.validate(cfg)
    cfg.balances = [Balance("deepseek"), Balance("deepseek")]
    assert "listed twice" in settings_ui.validate(cfg)
    cfg = Config()
    cfg.providers = [Provider("nvidia nim")]
    assert "no spaces" in settings_ui.validate(cfg)
    cfg = Config()
    cfg.servers = [Server(url="ftp://box")]
    assert "address like" in settings_ui.validate(cfg)
    cfg = Config()
    cfg.title = ["claude_plan", "calls", "provider:a", "provider:b", "provider:c"]
    assert "up to 4" in settings_ui.validate(cfg)
    cfg = Config()
    cfg.forge.mac = "nope"
    assert "network card" in settings_ui.validate(cfg)
    cfg = Config()
    cfg.thresholds.plan_warn = 90
    assert "amber" in settings_ui.validate(cfg)


def test_settings_dialog_collects(qtbot) -> None:
    d = settings_ui.SettingsDialog(Config())
    qtbot.addWidget(d)
    d.intervals["forge"].setValue(90)
    d.balance_grid.add_row(["moonshot", "", "", "1.25"])
    d.balance_grid.add_row(["openrouter"])  # just the provider: kept, with the default alert level
    d.provider_grid.add_row(["groq", "Groq", "GQ", "openai/gpt-oss, groq/", 30, 0])
    d.provider_grid.add_row([])  # nothing typed: left out
    d.server_grid.add_row(["Box", "http://192.168.1.9:11434/", "ollama", ""])
    gone = d.names_grid.add_row(["gpt-oss", "GPT OSS"])
    d.names_grid.remove_row(gone[0])
    c = d.collect()
    assert c.intervals.forge == 90
    assert c.balances == [Balance("moonshot", low="1.25"), Balance("openrouter", low="0.50")]
    assert c.providers == [Provider("groq", "Groq", "GQ", ["openai/gpt-oss", "groq/"], per_minute=30)]
    assert c.servers == [Server("Box", "http://192.168.1.9:11434", "ollama")]
    assert c.model_names == {}
    assert settings_ui.validate(c) == ""


def test_updater_checks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    sums = updater.parse_sums("a" * 64 + "  EG-Bar-macos-x86_64.zip\nbad line\n")
    assert sums == {"EG-Bar-macos-x86_64.zip": "a" * 64}
    with pytest.raises(updater.UpdateFailed, match="source run"):
        updater.install({})
    monkeypatch.setattr(updater.secrets, "github_token", lambda: "t")
    name = updater.asset_name()

    def fake_download(client, asset_id, dest):
        dest.write_text("SUMS" if asset_id == 1 else "payload", "utf-8")
        if asset_id == 1:
            dest.write_text("0" * 64 + f"  {name}\n", "utf-8")

    monkeypatch.setattr(updater, "_download", fake_download)
    with pytest.raises(updater.UpdateFailed, match="checksum"):
        updater.download_verified({"SHA256SUMS": 1, name: 2}, tmp_path)
    with pytest.raises(updater.UpdateFailed, match="has no"):
        updater.download_verified({name: 2}, tmp_path)


def test_cli_text_and_json(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cli, "collect_once", status)
    assert cli.main(["--text"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("[good] C 30% · AI 0") and "Models" in out
    assert cli.main(["--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["title"] == "C 30% · AI 0" and data["sections"]


def test_cli_out_file_and_windowed_build_without_stdout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(cli, "collect_once", status)
    out = tmp_path / "once.json"
    assert cli.main(["--once", "--out", str(out)]) == 0
    assert json.loads(out.read_text("utf-8"))["sections"]
    monkeypatch.setattr(cli.sys, "stdout", None)  # the windowed Windows build has no stdout
    assert cli.main(["--json"]) == 0  # must not crash (a crash there shows a dialog that blocks)


def test_sub_lines_are_folded_until_the_parent_is_clicked(qtbot) -> None:
    p = Panel(popup=False)
    qtbot.addWidget(p)
    p.show()
    p.set_status(status(), stale=False, busy=False)
    rows = p.findChildren(LineRow)
    parent = next(r for r in rows if r.line.text.startswith("AI proxy:"))
    child = next(r for r in rows if r.line.sub)
    assert parent.kid_count == 1 and not child.isVisible()
    parent.set_open(True)
    assert child.isVisible()
    parent.set_open(False)
    assert not child.isVisible()


def test_low_balance_shows_heads_up_with_dismiss_and_coins(qtbot) -> None:
    from PySide6.QtWidgets import QFrame, QPushButton

    p = Panel(popup=False)
    qtbot.addWidget(p)
    s = low_status()
    p.set_status(s, stale=False, busy=False)
    assert p.findChildren(QFrame, "notice") and not p.findChildren(QFrame, "needs")
    ds = next(r for r in p.findChildren(LineRow) if r.line.text.startswith("DeepSeek"))
    assert ds.findChildren(Coins)
    others = [r for r in p.findChildren(LineRow) if not r.line.low]
    assert others and not any(r.findChildren(Coins) for r in others)
    btn = next(b for b in p.findChildren(QPushButton) if b.accessibleName() == "Dismiss")
    with qtbot.waitSignal(p.dismiss_requested) as sig:
        btn.click()
    assert sig.args == ["deepseek_low"]


def test_cli_text_shows_notices(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr(cli, "collect_once", low_status)
    assert cli.main(["--text"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("[good]")  # a low balance does not change the bar level
    assert "  ~ DeepSeek balance low: $0.12  -> https://platform.deepseek.com/top_up" in out
