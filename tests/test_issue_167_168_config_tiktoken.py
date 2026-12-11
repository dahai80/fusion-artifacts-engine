import hashlib
import json
from pathlib import Path

import tiktoken

from fusion_artifacts_engine import token_counter
from fusion_artifacts_engine.config import ArtifactEngineConfig, load_config

BUNDLED_BLOB = Path(token_counter.__file__).parent / "tokenizer" / "cl100k_base.tiktoken"


def test_config_warns_on_unknown_key_under_known_section(tmp_path, caplog):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(
        "storage:\n"
        "  root: %s\n"
        "  storage_root: /typo/would-be-silent\n" % (tmp_path / "data")
    )
    import logging

    with caplog.at_level(logging.WARNING, logger="fusion_artifacts_engine.config"):
        cfg = load_config(cfg_file)
    assert any("storage.storage_root" in r.message for r in caplog.records)
    # the correct key still applies
    assert str(cfg.storage_root) == str((tmp_path / "data").expanduser())


def test_config_warns_on_unknown_section(tmp_path, caplog):
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("not_a_section:\n  foo: 1\nsecurity:\n  allow_no_auth: true\n")
    import logging

    with caplog.at_level(logging.WARNING, logger="fusion_artifacts_engine.config"):
        cfg = load_config(cfg_file)
    assert any("unknown config section: not_a_section" in r.message for r in caplog.records)
    assert cfg.allow_no_auth is True


def test_config_valid_keys_produce_no_unknown_warnings(tmp_path, caplog):
    import logging

    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text("server:\n  port: 11599\nsecurity:\n  allow_no_auth: true\n")
    with caplog.at_level(logging.WARNING, logger="fusion_artifacts_engine.config"):
        load_config(cfg_file)
    unknown = [r for r in caplog.records if "unknown config" in r.message or "unknown config key" in r.message]
    assert unknown == []


def test_bundled_cl100k_blob_hash_matches_tiktoken_pin():
    # the blob must be byte-identical to the one tiktoken_ext.openai_public pins
    assert BUNDLED_BLOB.is_file()
    sha = hashlib.sha256(BUNDLED_BLOB.read_bytes()).hexdigest()
    assert sha == "223921b76ee99bde995b7ff738513eef100fb51d18c93597a113bcffe865b2a7"


def test_encoder_builds_from_bundled_blob_no_network():
    token_counter._encoder = None
    enc = token_counter._get_encoder()
    assert isinstance(enc, tiktoken.Encoding)
    # identical vocabulary to tiktoken's own registry encoding
    ref = tiktoken.get_encoding("cl100k_base")
    assert enc.n_vocab == ref.n_vocab
    assert enc.encode("hello world") == ref.encode("hello world")


def test_count_tokens_matches_registry_encoder_ascii_and_cjk():
    token_counter._encoder = None
    ref = tiktoken.get_encoding("cl100k_base")
    samples = [
        "plain ascii text for token counting",
        "中文内容也要逐字节一致：测试 token 计数路径",
        json.dumps({"key": "value", "n": 123}, ensure_ascii=False),
    ]
    for s in samples:
        assert token_counter.count_tokens(s) == len(ref.encode(s))
    token_counter.clear_token_cache()


def test_encoder_falls_back_when_bundle_missing(monkeypatch):
    token_counter._encoder = None
    monkeypatch.setattr(token_counter, "_BUNDLED_BLOB", Path("/nonexistent/blob"))
    calls = []
    monkeypatch.setattr(tiktoken, "get_encoding", lambda name: calls.append(name) or "stub")
    assert token_counter._get_encoder() == "stub"
    assert calls == ["cl100k_base"]
    token_counter._encoder = None


def test_config_default_allow_no_auth_false():
    # #166 deploy sanity: fail-closed default unchanged
    cfg = ArtifactEngineConfig(storage_root="/tmp/unused-167-168")
    assert cfg.allow_no_auth is False
