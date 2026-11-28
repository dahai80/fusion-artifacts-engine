import base64
import shutil
import tempfile
from pathlib import Path

import pytest

from fusion_artifacts_engine import vision
from fusion_artifacts_engine.config import ArtifactEngineConfig
from fusion_artifacts_engine.engine import ArtifactEngine
from fusion_artifacts_engine.rpc.methods import RPCHandler


@pytest.fixture
def handler():
    tmp = Path(tempfile.mkdtemp())
    cfg = ArtifactEngineConfig(storage_root=tmp / "artifacts", allow_no_auth=True)
    eng = ArtifactEngine(cfg)
    h = RPCHandler(eng)
    yield h, eng
    eng.close()
    shutil.rmtree(tmp)


PNG_1PX = base64.b64encode(
    bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108020000009077"
        "53de0000000c4944415408d763f8cfc00000030101"
        "00c9fe92ef0000000049454e44ae426082"
    )
).decode()


def _params(**overrides):
    base = {"session_id": "sess-v", "image": PNG_1PX}
    base.update(overrides)
    return base


async def test_create_from_image_happy_path(handler, monkeypatch):
    h, eng = handler

    async def fake_describe(**kwargs):
        assert kwargs["base_url"] == cfg.ai_base_url
        assert kwargs["image"] == PNG_1PX
        return {"text": "A small red square.", "model": "vlm-test"}

    cfg = eng.config
    monkeypatch.setattr(vision, "describe_image", fake_describe)
    r = await h.dispatch("artifact.create_from_image", _params(name="shot"))
    assert r["artifact"]["type"] == "markdown"
    assert r["vlm"] == {"model": "vlm-test", "text_chars": len("A small red square.")}
    arts = eng.storage.list_artifacts("sess-v")
    assert len(arts) == 1
    stored = await h.dispatch("artifact.get_content", {"artifact_id": arts[0].id})
    assert "A small red square." in stored["content"]
    assert "vlm-test" in stored["content"]


async def test_create_from_image_mermaid_detection(handler, monkeypatch):
    h, _eng = handler

    async def fake_describe(**kwargs):
        return {"text": "Flow:\n```mermaid\ngraph TD; A-->B;\n```", "model": "vlm-test"}

    monkeypatch.setattr(vision, "describe_image", fake_describe)
    r = await h.dispatch("artifact.create_from_image", _params())
    assert r["artifact"]["type"] == "mermaid"


async def test_create_from_image_vlm_failure_maps_to_business_rule(handler, monkeypatch):
    h, eng = handler
    from fusion_artifacts_engine.rpc.errors import BusinessRuleError

    async def fake_describe(**kwargs):
        raise vision.VisionError("VLM HTTP 500: boom")

    monkeypatch.setattr(vision, "describe_image", fake_describe)
    with pytest.raises(BusinessRuleError, match="image analysis failed"):
        await h.dispatch("artifact.create_from_image", _params())
    assert eng.storage.list_artifacts("sess-v") == []


async def test_create_from_image_idempotent_replay(handler, monkeypatch):
    h, _eng = handler
    calls = {"n": 0}

    async def fake_describe(**kwargs):
        calls["n"] += 1
        return {"text": "A small red square.", "model": "vlm-test"}

    monkeypatch.setattr(vision, "describe_image", fake_describe)
    first = await h.dispatch(
        "artifact.create_from_image",
        _params(idempotency_key="op-img-1"),
    )
    replay = await h.dispatch(
        "artifact.create_from_image",
        _params(idempotency_key="op-img-1", image="data:image/png;base64,AAAA"),
    )
    assert replay["artifact"]["id"] == first["artifact"]["id"]
    assert replay["deduplicated"] is True
    assert calls["n"] == 1
    assert len(_eng.storage.list_artifacts("sess-v")) == 1


async def test_create_from_image_requires_image(handler):
    h, _eng = handler
    with pytest.raises(ValueError, match="image is required"):
        await h.dispatch("artifact.create_from_image", {"session_id": "s"})


def test_to_data_url_passthrough_and_base64():
    url = "data:image/png;base64,AAAA"
    assert vision._to_data_url(url) == url
    raw = base64.b64encode(b"bin").decode()
    assert vision._to_data_url(raw).endswith("," + raw)
    with pytest.raises(vision.VisionError, match="local image file not found"):
        vision._to_data_url("./does-not-exist.png")


def test_to_data_url_base64_with_slashes_not_mistaken_for_path():
    raw = base64.b64encode(b"\xff" * 48).decode()
    assert "/" in raw
    assert vision._to_data_url(raw).endswith("," + raw)


def test_to_data_url_long_base64_not_stat_as_path():
    # a base64 blob longer than NAME_MAX raises OSError[Errno 63] from
    # os.stat (not ValueError) — must fall through to the base64 branch
    raw = base64.b64encode(b"\x89PNG-real-image-bytes" * 40).decode()
    assert vision._to_data_url(raw).endswith("," + raw)
