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
    cfg.sections.usage = False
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
        'version = 1\n[intervals]\nforge = -5\nopencode = 99\n[sections]\nusage = "yes"\nforge = false\n',
        encoding="utf-8",
    )
    cfg, _ = config.load()
    assert cfg.intervals.forge == 60  # negative refused
    assert cfg.intervals.opencode == 99  # good value kept (positive control)
    assert cfg.sections.usage is True  # wrong type refused
    assert cfg.sections.forge is False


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
