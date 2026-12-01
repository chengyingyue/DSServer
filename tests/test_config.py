from __future__ import annotations

from pathlib import Path

import pytest

from dsserver.config import Config, load_config
from dsserver.pool import PoolConfigError


def test_port_for_selects_prod_and_test():
    config = Config(port=8787, test_port=8789)
    assert config.port_for("prod") == 8787
    assert config.port_for("test") == 8789


def test_load_config_reads_test_port_and_smart_zone(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        'port = 9000\ntest_port = 9001\nsmart_zone_tokens = 120000\n', encoding="utf-8"
    )
    config = load_config(path)
    assert config.port == 9000
    assert config.test_port == 9001
    assert config.smart_zone_tokens == 120000


def test_load_config_defaults_test_port_and_smart_zone(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("port = 8787\n", encoding="utf-8")
    config = load_config(path)
    assert config.test_port == 8789
    assert config.smart_zone_tokens == 150000


def test_load_config_reads_cooldown_seconds(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("cooldown_seconds = 90\n", encoding="utf-8")
    assert load_config(path).cooldown_seconds == 90.0


def test_load_config_defaults_cooldown_to_one_minute(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text("port = 8787\n", encoding="utf-8")
    assert load_config(path).cooldown_seconds == 60.0


def test_load_config_reads_rate_limits(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        '[rate_limits."gemini-3.6-flash"]\nrpm = 4\ntpm = 180000\n'
        '[rate_limits."gemini-3.5-flash-lite"]\nrpm = 12\ntpm = 180000\n',
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.rate_limits["gemini-3.6-flash"].rpm == 4
    assert config.rate_limits["gemini-3.6-flash"].tpm == 180000
    assert config.rate_limits["gemini-3.5-flash-lite"].rpm == 12


def test_load_config_ignores_invalid_rate_limits(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        '[rate_limits."bad"]\nrpm = 0\ntpm = 100\n'
        '[rate_limits."also-bad"]\nrpm = 1\n',
        encoding="utf-8",
    )
    assert load_config(path).rate_limits == {}


def test_repo_configs_do_not_share_ports():
    root = Path(__file__).resolve().parents[1]
    deepseek = load_config(root / "config.toml")
    gemini = load_config(root / "config-gemini.toml")
    deepseek_ports = {deepseek.port, deepseek.test_port}
    gemini_ports = {gemini.port, gemini.test_port}
    overlap = deepseek_ports & gemini_ports
    assert not overlap, (
        "config.toml and config-gemini.toml share port(s): "
        f"{sorted(overlap)}"
    )


def test_gemini_repo_config_uses_230k_tpm_for_every_model():
    root = Path(__file__).resolve().parents[1]
    gemini = load_config(root / "config-gemini.toml")
    assert gemini.rate_limits, "expected per-model rate limits in config-gemini.toml"
    assert all(limit.tpm == 230000 for limit in gemini.rate_limits.values())


def test_repo_gemini_pool_is_single_family_and_tier():
    root = Path(__file__).resolve().parents[1]
    gemini = load_config(root / "config-gemini.toml")
    assert "gemini-3-flash" in gemini.pools
    pool = gemini.pools["gemini-3-flash"]
    assert set(pool.members) == {
        "gemini-3.6-flash",
        "gemini-3.8-flash",
        "gemini-3-flash-preview",
    }
    assert "gemini-3-flash-lite" in gemini.pools
    assert set(gemini.pools["gemini-3-flash-lite"].members) == {
        "gemini-3.5-flash-lite",
        "gemini-3.1-flash-lite",
    }


def test_load_config_reads_pools(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        '[rate_limits."m1"]\nrpm = 4\ntpm = 230000\n'
        '[rate_limits."m2"]\nrpm = 4\ntpm = 230000\n'
        '[pools."flash"]\nmembers = ["m1", "m2"]\n',
        encoding="utf-8",
    )
    config = load_config(path)
    assert config.pools["flash"].members == ("m1", "m2")


def test_load_config_rejects_bad_pool_with_path(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        '[rate_limits."m1"]\nrpm = 4\ntpm = 230000\n'
        '[pools."bad"]\nmembers = ["m1", "missing"]\n',
        encoding="utf-8",
    )
    with pytest.raises(PoolConfigError, match="config.toml"):
        load_config(path)
