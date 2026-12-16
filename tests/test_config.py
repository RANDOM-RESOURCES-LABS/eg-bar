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
    assert cfg.balances == [] and cfg.providers == [] and cfg.servers == []  # nothing of anyone's setup built in
    assert config.Balance("deepseek").low_dec() == __import__("decimal").Decimal("0.50")


def test_save_then_load_round_trip() -> None:
    cfg = Config()
    cfg.intervals.forge = 120
    cfg.show = {"balance:deepseek": False, "cli:random": True, "provider:groq": True}
    cfg.setup_done = True
    cfg.harnesses = [config.Harness("Random", "random")]
    cfg.providers = [config.Provider("groq", "Groq", "GQ", ["openai/gpt-oss"], per_minute=30, note="free tier")]
    cfg.balances = [config.Balance("moonshot", "Kimi", "~/keys/kimi.key", "2.00")]
    cfg.servers = [config.Server("Box", "http://192.168.1.9:11434", "ollama")]
    cfg.model_names = {"gpt-oss-120b": "GPT OSS"}
    cfg.title = ["claude_plan", "provider:groq", "balance:moonshot"]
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
    assert cfg.show == {"balance:deepseek": False}  # unknown item, wrong type and a bad program name left out
    assert cfg.harnesses == [config.Harness("Random", "random")]  # duplicate and unsafe program refused


def test_version_1_sections_become_item_switches() -> None:
    p = Path(os.environ["EGBAR_HOME"]) / "config.toml"
    p.parent.mkdir(parents=True)
    p.write_text("version = 1\n[sections]\nusage = false\nforge = true\n", encoding="utf-8")
    cfg, _ = config.load()
    assert cfg.show["balance:deepseek"] is False and cfg.show["provider:groq"] is False  # Usage was off: items off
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


def test_version_2_built_in_providers_and_deepseek_become_generic() -> None:
    p = Path(os.environ["EGBAR_HOME"]) / "config.toml"
    p.parent.mkdir(parents=True)
    p.write_text(
        'version = 2\n[thresholds]\nnvidia_rpm = 40\ncohere_month = 1000\ndeepseek_low = "1.50"\nplan_bad = 90\n'
        "[intervals]\ndeepseek = 600\n"
        "[show]\nnvidia = true\ncohere = true\ncloudflare = false\ngroq = false\ndeepseek = true\n",
        encoding="utf-8",
    )
    cfg, warning = config.load()
    assert warning == "" and cfg.version == config.CONFIG_VERSION
    assert cfg.show == {
        "provider:nvidia_nim": True,
        "provider:cohere": True,
        "provider:cloudflare": False,
        "provider:groq": False,
        "balance:deepseek": True,
    }
    by_id = {pr.id: pr for pr in cfg.providers}
    assert by_id["nvidia_nim"] == config.Provider("nvidia_nim", "NVIDIA", "NV", ["nvidia/"], per_minute=40)
    assert by_id["cohere"].per_month == 1000
    assert by_id["cloudflare"].match == ["@cf/", "cf-embed"]  # switched off, still counted as itself
    assert "groq" not in by_id  # nothing to carry: its own provider field names it
    assert cfg.balances == [config.Balance("deepseek", low="1.50")]
    assert cfg.intervals.balances == 600 and cfg.thresholds.plan_bad == 90
    config.save(cfg)
    again, _ = config.load()
    assert again == cfg  # migrating twice changes nothing


def test_version_2_with_things_switched_off_carries_no_limits() -> None:
    p = Path(os.environ["EGBAR_HOME"]) / "config.toml"
    p.parent.mkdir(parents=True)
    p.write_text('version = 2\n[thresholds]\nnvidia_rpm = 40\ndeepseek_low = "1.50"\n', encoding="utf-8")
    cfg, _ = config.load()
    assert cfg.providers == [] and cfg.balances == [] and cfg.show == {}
