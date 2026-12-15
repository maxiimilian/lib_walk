import importlib
import os

import pytest

from libwalk_core import config


def reload(monkeypatch, value):
    if value is None:
        monkeypatch.delenv("ZC_CONFIG", raising=False)
    else:
        monkeypatch.setenv("ZC_CONFIG", value)
    return importlib.reload(config)


def test_profiles_override_defaults(monkeypatch):
    c = reload(monkeypatch, "vps")
    assert c.cfg.llm.chat == "deepseek" and c.cfg.llm.providers.openrouter.concurrency == 8
    assert c.cfg.embed.model == "BAAI/bge-m3"  # kept from default.yaml
    assert c.cfg.server.host == "0.0.0.0" and c.cfg.devices.cuda_visible_devices == ""
    c = reload(monkeypatch, "workstation")
    assert c.cfg.docling.mode == "server" and c.cfg.devices.cuda_visible_devices == "2" and c.cfg.vllm.gpus == "2"
    c = reload(monkeypatch, "laptop")
    assert c.cfg.docling.mode == "local" and c.cfg.paths.pdfs.startswith("~/Zotero")


def test_extends_and_paths(monkeypatch, tmp_path):
    f = tmp_path / "mine.yaml"
    f.write_text("extends: vps\nserver:\n  port: 9999\n")
    c = reload(monkeypatch, str(f))
    assert c.cfg.server.port == 9999 and c.cfg.server.host == "0.0.0.0"  # port here, host from vps
    assert c.cfg.llm.chat == "deepseek"  # from vps
    assert c.DATA_DIR == c.ROOT / "data" and c.SUMMARY_DIR == c.DATA_DIR / "work" / "3_summaries"
    assert c.BUNDLE_DIR == c.ROOT / "data" / "bundle" and c.TOPIC_TREE_PATH == c.ROOT / "data" / "curated" / "topic_tree.yaml"


def test_root_from_the_environment(monkeypatch, tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "default.yaml").write_text((config.CONFIG_DIR / "default.yaml").read_text())
    monkeypatch.setenv("LIBWALK_ROOT", str(tmp_path))
    c = reload(monkeypatch, None)
    assert c.ROOT == tmp_path and c.CURATED_DIR == tmp_path / "data" / "curated"


def test_a_leftover_local_toml_is_refused(monkeypatch, tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "default.yaml").write_text((config.CONFIG_DIR / "default.yaml").read_text())
    (tmp_path / "config" / "local.toml").write_text('extends = "workstation"\n')
    monkeypatch.setenv("LIBWALK_ROOT", str(tmp_path))
    with pytest.raises(SystemExit, match="local.yaml"):
        reload(monkeypatch, None)


def test_unknown_profile(monkeypatch):
    with pytest.raises(SystemExit):
        reload(monkeypatch, "no-such-profile")


def test_secret(monkeypatch):
    monkeypatch.setenv("ZC_TEST_SECRET", "x")
    assert config.secret("ZC_TEST_SECRET") == "x" and config.secret("") == ""


def teardown_module():
    os.environ.pop("ZC_CONFIG", None)
    os.environ.pop("LIBWALK_ROOT", None)
    importlib.reload(config)
