import os
import tempfile
from pathlib import Path

import pytest

from fusion_artifacts_engine import ai_client, vision
from fusion_artifacts_engine.config import ArtifactEngineConfig
from fusion_artifacts_engine.engine import ArtifactEngine
from fusion_artifacts_engine.rpc.methods import RPCHandler

TINY_PNG_B64 = "iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAYAAADED76LAAAAFElEQVR4nGP8z8DwnwEPYMInOXwUAADtmwT9ZHTOtgAAAABJRU5ErkJggg=="

VLM_JSON_REPLY = (
    '{"topic": "Red square", "summary": "A solid red square", '
    '"steps": [{"title": "Shape", "detail": "8x8 square"}, '
    '{"title": "Color", "detail": "pure red"}], "parameters": []}'
)


@pytest.fixture
def handler():
    tmp = Path(tempfile.mkdtemp())
    cfg = ArtifactEngineConfig(storage_root=tmp / "artifacts", allow_no_auth=True)
    eng = ArtifactEngine(cfg)
    h = RPCHandler(eng)
    yield h, eng


def _fake_chat(reply=VLM_JSON_REPLY, seen=None):
    async def fake_chat(base_url, model, messages, **kw):
        if seen is not None:
            seen["base_url"] = base_url
            seen["model"] = model
            seen["messages"] = messages
        return reply

    return fake_chat


def _fake_list(models=None):
    listed = models if models is not None else ["test-vlm"]

    async def fake_list(base_url, timeout=10.0, api_key=None):
        return listed

    return fake_list


async def test_create_with_base64_image_renders_visual_artifact(handler, monkeypatch):
    h, _ = handler
    seen = {}
    monkeypatch.setattr(ai_client, "chat", _fake_chat(seen=seen))
    monkeypatch.setattr(ai_client, "list_models", _fake_list())
    result = await h.dispatch(
        "artifact.create",
        {
            "session_id": "s-vision",
            "name": "vision-art",
            "type": "markdown",
            "content": "placeholder",
            "image_input": {"base64": TINY_PNG_B64, "media_type": "image/png"},
        },
    )
    art = result["artifact"]
    # vision path forces the rendered visual artifact type
    assert art["type"] == "html"
    assert art["metadata"]["vision_status"] == "ok"
    assert art["metadata"]["vision_model"]
    # placeholder content replaced by rendered flow_card HTML
    assert result["version"]["content"].startswith("<!DOCTYPE html>")
    assert "flow-container" in result["version"]["content"]
    # VLM call carried the image part as a data URI
    content = seen["messages"][-1]["content"]
    assert isinstance(content, list)
    assert content[1]["type"] == "image_url"
    assert content[1]["image_url"]["url"].startswith("data:image/png;base64,")


async def test_create_with_url_image_uses_url_directly(handler, monkeypatch):
    h, _ = handler
    seen = {}
    monkeypatch.setattr(ai_client, "chat", _fake_chat(seen=seen))
    monkeypatch.setattr(ai_client, "list_models", _fake_list())
    result = await h.dispatch(
        "artifact.create",
        {
            "session_id": "s-vision-url",
            "name": "vision-url",
            "type": "html",
            "content": "placeholder",
            "image_input": {"url": "https://example.com/img.png"},
        },
    )
    assert result["artifact"]["metadata"]["vision_status"] == "ok"
    content = seen["messages"][-1]["content"]
    assert content[1]["image_url"]["url"] == "https://example.com/img.png"


async def test_vlm_failure_keeps_artifact_creation_alive(handler, monkeypatch):
    h, eng = handler

    async def broken_chat(base_url, model, messages, **kw):
        raise ConnectionError("vlm down")

    monkeypatch.setattr(ai_client, "chat", broken_chat)
    monkeypatch.setattr(ai_client, "list_models", _fake_list())
    result = await h.dispatch(
        "artifact.create",
        {
            "session_id": "s-vision-fail",
            "name": "vision-fail",
            "type": "html",
            "content": "placeholder",
            "image_input": {"base64": TINY_PNG_B64},
        },
    )
    art = result["artifact"]
    # never crash the creation, never stay silent
    assert art["metadata"]["vision_status"] == "failed"
    assert "vlm down" in art["metadata"]["vision_error"]
    stored = eng.get_artifact(art["id"])
    assert stored is not None
    assert stored.metadata["vision_status"] == "failed"


async def test_image_input_without_url_or_base64_rejected(handler):
    h, _ = handler
    with pytest.raises(ValueError):
        await h.dispatch(
            "artifact.create",
            {
                "session_id": "s-bad",
                "name": "bad-image",
                "type": "html",
                "content": "x",
                "image_input": {"media_type": "image/png"},
            },
        )


async def test_image_input_non_object_rejected(handler):
    h, _ = handler
    with pytest.raises(ValueError):
        await h.dispatch(
            "artifact.create",
            {
                "session_id": "s-bad2",
                "name": "bad-image2",
                "type": "html",
                "content": "x",
                "image_input": "not-an-object",
            },
        )


async def test_vision_model_resolution_prefers_configured(handler):
    cfg = ArtifactEngineConfig()
    cfg.ai_vision_model = "my-vlm"
    got = await vision.resolve_vision_model("http://x", cfg.ai_vision_model, None)
    assert got == "my-vlm"


async def test_vision_model_auto_pick_scans_models(monkeypatch):
    async def fake_list(base_url, timeout=10.0, api_key=None):
        return ["Qwen3-8B", "mlx-community--Qwen2.5-VL-7B-Instruct-4bit", "bge-m3"]

    monkeypatch.setattr(ai_client, "list_models", fake_list)
    got = await vision.resolve_vision_model("http://x", "", None)
    assert got == "mlx-community--Qwen2.5-VL-7B-Instruct-4bit"


async def test_vision_model_auto_pick_no_vlm_raises(monkeypatch):
    async def fake_list(base_url, timeout=10.0, api_key=None):
        return ["Qwen3-8B", "bge-m3"]

    monkeypatch.setattr(ai_client, "list_models", fake_list)
    with pytest.raises(RuntimeError):
        await vision.resolve_vision_model("http://x", "", None)


def test_parse_description_handles_fenced_json():
    fenced = "```json\n" + VLM_JSON_REPLY + "\n```"
    desc = vision.parse_description(fenced)
    assert desc["topic"] == "Red square"
    assert len(desc["steps"]) == 2


def test_parse_description_falls_back_to_raw_text():
    desc = vision.parse_description("this is not json at all")
    assert desc["steps"][0]["detail"] == "this is not json at all"


def test_build_flow_card_dsl_is_schema_valid():
    from fusion_artifacts_engine.dsl_parser import validate_dsl_object

    desc = vision.parse_description(VLM_JSON_REPLY)
    dsl = vision.build_flow_card_dsl(desc)
    assert validate_dsl_object(dsl) == []
    assert dsl["meta"]["visual_type"] == "flow_card"
    assert len(dsl["pipeline"]) == 2


def test_build_flow_card_dsl_empty_description_valid():
    from fusion_artifacts_engine.dsl_parser import validate_dsl_object

    dsl = vision.build_flow_card_dsl({})
    assert validate_dsl_object(dsl) == []


async def test_create_without_image_input_unaffected(handler):
    h, _ = handler
    result = await h.dispatch(
        "artifact.create",
        {
            "session_id": "s-plain",
            "name": "plain",
            "type": "markdown",
            "content": "# plain doc",
        },
    )
    art = result["artifact"]
    assert art["type"] == "markdown"
    assert (art["metadata"] or {}).get("vision_status") is None
    assert result["version"]["content"] == "# plain doc"


@pytest.mark.skipif(
    os.environ.get("FUSION_VISION_LIVE") != "1",
    reason="live VLM test - opt in with FUSION_VISION_LIVE=1 and a fusion-mlx VLM loaded",
)
async def test_live_vision_chain_end_to_end(handler):
    # Live integration: real fusion-mlx VLM at cfg.ai_base_url. Skipped in CI;
    # run manually: FUSION_VISION_LIVE=1 pytest tests/test_vision_chain.py -k live
    h, eng = handler
    cfg = eng.config
    models = await ai_client.list_models(cfg.ai_base_url)
    vlm = [m for m in models if "vl" in m.lower()]
    if not vlm:
        pytest.skip("no VLM model loaded at fusion-mlx")
    result = await h.dispatch(
        "artifact.create",
        {
            "session_id": "s-live-vision",
            "name": "live-vision",
            "type": "html",
            "content": "placeholder",
            "image_input": {"base64": TINY_PNG_B64, "media_type": "image/png"},
        },
    )
    art = result["artifact"]
    assert art["metadata"]["vision_status"] == "ok"
    assert result["version"]["content"].startswith("<!DOCTYPE html>")
