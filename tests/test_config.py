import importlib
import os

import pytest

import config


def reload(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("ZC_CONFIG", raising=False)
    else:
        monkeypatch.setenv("ZC_CONFIG", value)
    return importlib.reload(config)


def test_profiles_override_defaults(monkeypatch):
    c = reload(monkeypatch, "vps")
    assert c.cfg.llm.steps == "openrouter" and c.cfg.llm.openrouter.concurrency == 8
    assert c.cfg.embed.model == "BAAI/bge-m3"  # kept from default.toml
    assert c.cfg.docling.mode == "local"


def test_extends_and_paths(monkeypatch, tmp_path):
    f = tmp_path / "mine.toml"
    f.write_text('extends = "docker"\n[server]\nport = 9999\n')
    c = reload(monkeypatch, str(f))
    assert c.cfg.server.port == 9999 and c.cfg.server.host == "0.0.0.0"
    assert str(c.DATA_DIR) == "/data" and c.SUMMARY_DIR == c.DATA_DIR / "4_summaries"


def test_unknown_profile(monkeypatch):
    with pytest.raises(SystemExit):
        reload(monkeypatch, "no-such-profile")


def test_secret(monkeypatch):
    monkeypatch.setenv("ZC_TEST_SECRET", "x")
    assert config.secret("ZC_TEST_SECRET") == "x" and config.secret("") == ""


def teardown_module():
    os.environ.pop("ZC_CONFIG", None)
    importlib.reload(config)
