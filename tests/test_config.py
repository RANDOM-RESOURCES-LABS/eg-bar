from __future__ import annotations

import os
from pathlib import Path

import pytest

from egbar import config
from egbar.config import Config


def test_missing_file_gives_defaults() -> None:
    cfg, warning = config.load()
    assert warning == ""
    assert cfg == Config()
    assert cfg.thresholds.deepseek_low_dec() == __import__("decimal").Decimal("0.50")


def test_save_then_load_round_trip() -> None:
    cfg = Config()
    cfg.intervals.forge = 120
    cfg.show = {"deepseek": False, "cli:random": True}
    cfg.setup_done = True
    cfg.harnesses = [config.Harness("Random", "random")]
    cfg.forge.ssh_host = "forge2"
    config.save(cfg)
    loaded, warning = config.load()
    assert warning == "" and loaded == cfg
    assert not list(Path(os.environ["EGBAR_HOME"]).glob("*.tmp"))


def test_corrupt_file_gives_defaults_and_a_warning() -> None:
    p = Path(os.environ["EGBAR_HOME"]) / "config.toml"
    p.parent.mkdir(parents=True)
    p.write_text("this is [not toml", encoding="utf-8")
    cfg, warning = config.load()
    assert cfg == Config()
    assert "could not be read" in warning


def test_bad_values_fall_back_to_defaults_one_by_one() -> None:
    p = Path(os.environ["EGBAR_HOME"]) / "config.toml"
    p.parent.mkdir(parents=True)
    p.write_text(
        'version = 2\nsetup_done = "yes"\n[intervals]\nforge = -5\nopencode = 99\n'
        '[show]\nusage = true\nforge = "no"\ndeepseek = false\n"cli:bad name" = true\n'
        '[[harnesses]]\nname = "Random"\nprogram = "random"\n'
        '[[harnesses]]\nname = "Again"\nprogram = "random"\n'
        '[[harnesses]]\nname = "Shell"\nprogram = "rm -rf /"\n',
        encoding="utf-8",
    )
    cfg, _ = config.load()
    assert cfg.intervals.forge == 60  # negative refused
    assert cfg.intervals.opencode == 99  # good value kept (positive control)
    assert cfg.setup_done is False  # wrong type refused
    assert cfg.show == {"deepseek": False}  # unknown item, wrong type and a bad program name left out
    assert cfg.harnesses == [config.Harness("Random", "random")]  # duplicate and unsafe program refused


def test_version_1_sections_become_item_switches() -> None:
    p = Path(os.environ["EGBAR_HOME"]) / "config.toml"
    p.parent.mkdir(parents=True)
    p.write_text("version = 1\n[sections]\nusage = false\nforge = true\n", encoding="utf-8")
    cfg, _ = config.load()
    assert cfg.show["deepseek"] is False and cfg.show["groq"] is False  # Usage was off: its items are off
    assert "forge" not in cfg.show and "proxy" not in cfg.show  # sections that were on: undecided
    assert cfg.setup_done is False


def test_upgrade_from_version_0() -> None:
    p = Path(os.environ["EGBAR_HOME"]) / "config.toml"
    p.parent.mkdir(parents=True)
    p.write_text('[routes]\nproxy_tunnel = "127.0.0.1:24000"\nlocal_tunnel = "127.0.0.1:28080"\n', encoding="utf-8")
    cfg, _ = config.load()
    assert cfg.version == config.CONFIG_VERSION
    assert cfg.forge.proxy_tunnel == "127.0.0.1:24000"
    assert cfg.forge.models_tunnel == "127.0.0.1:28080"


def test_write_is_atomic(monkeypatch: pytest.MonkeyPatch) -> None:
    first = Config()
    first.forge.ssh_host = "original"
    config.save(first)

    def boom(src: object, dst: object) -> None:
        raise OSError("disk full")

    second = Config()
    second.forge.ssh_host = "half-written"
    with monkeypatch.context() as m:
        m.setattr(config.os, "replace", boom)
        with pytest.raises(OSError, match="disk full"):
            config.save(second)
    loaded, _ = config.load()
    assert loaded.forge.ssh_host == "original"
