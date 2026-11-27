from __future__ import annotations

from pathlib import Path

from dsserver.config import Config, load_config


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
