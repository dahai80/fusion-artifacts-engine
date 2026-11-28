import json
import logging

from fusion_artifacts_engine import ai_client

logger = logging.getLogger(__name__)

# Issue #142: multimodal chain - image input -> fusion-mlx VLM -> rendered artifact.
# This module owns the VLM call contract and the deterministic description -> DSL
# conversion. The engine only consumes describe_image() + build_flow_card_dsl().

VISION_PROMPT = (
    "You are an image analysis engine for an artifact rendering pipeline. "
    "Analyze the image and reply with ONLY a JSON object, no markdown fences, "
    "in this exact shape: "
    '{"topic": "<short title>", '
    '"summary": "<one sentence description>", '
    '"steps": [{"title": "<step title>", "detail": "<what happens in this step>"}], '
    '"parameters": [{"label": "<name>", "value": "<value>", "unit": "<unit or empty>"}]}. '
    "Use 2 to 6 steps. Empty lists are allowed."
)

# Model-name hint used when auto-picking a VLM from /v1/models
# (matches mlx-community--Qwen2.5-VL-* and similar).
VL_MODEL_HINT = "vl"

MAX_VISION_TOKENS = 2048


def resolve_image_url(image_input: dict) -> str:
    # Contract-level validation: exactly one of url / base64 is required. Raises
    # ValueError (caller-visible 4xx), unlike VLM runtime failures which degrade
    # to vision_status=failed.
    url = str(image_input.get("url") or "").strip()
    if url:
        return url
    b64 = str(image_input.get("base64") or "").strip()
    if not b64:
        raise ValueError("image_input requires either 'url' or 'base64'")
    media_type = str(image_input.get("media_type") or "image/png").strip()
    if not media_type.startswith("image/"):
        raise ValueError(f"image_input.media_type must be an image/* type, got: {media_type!r}")
    return f"data:{media_type};base64,{b64}"


def build_image_parts(image_input: dict, prompt: str) -> list[dict]:
    # Build OpenAI-style multimodal content parts.
    return [
        {"type": "text", "text": prompt},
        {"type": "image_url", "image_url": {"url": resolve_image_url(image_input)}},
    ]


async def resolve_vision_model(base_url: str, requested: str, api_key: str | None) -> str:
    if requested and requested.strip():
        return requested.strip()
    models = await ai_client.list_models(base_url, api_key=api_key)
    for model in models:
        if VL_MODEL_HINT in model.lower():
            logger.info("Vision model auto-picked from /v1/models: %s", model)
            return model
    raise RuntimeError(
        f"No vision model found at {base_url} (no name containing {VL_MODEL_HINT!r}); "
        "set ai_vision_model explicitly"
    )


def parse_description(text: str) -> dict:
    # Best-effort JSON extraction from a VLM reply. Falls back to a single-step
    # description carrying the raw text so the chain never depends on model manners.
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    start = raw.find("{")
    end = raw.rfind("}")
    if start != -1 and end > start:
        try:
            parsed = json.loads(raw[start : end + 1])
            if isinstance(parsed, dict):
                return parsed
        except json.JSONDecodeError as exc:
            logger.warning("Vision description JSON parse failed: %s", exc)
    logger.warning("Vision reply not JSON, using raw text as single step")
    return {"topic": "", "steps": [{"title": "Image description", "detail": raw}]}


def build_flow_card_dsl(description: dict) -> dict:
    # Deterministic description -> schema-valid flow_card DSL (universal fallback
    # primitive with 100% render guarantee). No model output is trusted structurally.
    topic = str(description.get("topic") or "").strip()
    steps_in = description.get("steps")
    if not isinstance(steps_in, list) or not steps_in:
        steps_in = [{"title": "Image description", "detail": str(description.get("summary") or "")}]
    n = max(1, len(steps_in))
    pipeline = []
    for i, step in enumerate(steps_in[:8]):
        if not isinstance(step, dict):
            continue
        pipeline.append(
            {
                "step": i + 1,
                "title": str(step.get("title") or f"Step {i + 1}"),
                "formula": str(step.get("detail") or ""),
                "eval": "",
                "result_unit": "",
                "visual_state": {
                    "progress_range": [i / n, (i + 1) / n],
                    "active_entities": [],
                    "action": "",
                },
            }
        )
    if not pipeline:
        pipeline = [
            {
                "step": 1,
                "title": "Image description",
                "formula": "",
                "eval": "",
                "result_unit": "",
                "visual_state": {
                    "progress_range": [0.0, 1.0],
                    "active_entities": [],
                    "action": "",
                },
            }
        ]
    parameters: dict = {}
    params_in = description.get("parameters")
    if isinstance(params_in, list):
        for param in params_in:
            if not isinstance(param, dict):
                continue
            label = str(param.get("label") or "").strip()
            if not label:
                continue
            parameters[label] = {
                "label": label,
                "value": param.get("value"),
                "unit": str(param.get("unit") or ""),
            }
    return {
        "meta": {
            "id": "vision-chain-flow-card",
            "grade": 7,
            "topic": topic or "Image analysis",
            "visual_type": "flow_card",
            "fallback_type": "flow_card",
        },
        "parameters": parameters,
        "entities": [],
        "pipeline": pipeline,
    }


VISION_FAILED_HTML = (
    "<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'>"
    "<title>Vision unavailable</title></head><body>"
    "<h1>Image analysis unavailable</h1>"
    "<p>The vision backend could not process this image. The artifact was still "
    "created; see metadata.vision_error for the failure reason.</p>"
    "</body></html>"
)


async def run_vision_chain(cfg, dispatcher, image_input) -> tuple[str, dict]:
    # Issue #142: image input -> fusion-mlx VLM description -> flow_card DSL ->
    # rendered HTML. Any failure is loud (logger.error) and non-fatal: the caller
    # still gets a created artifact with vision_status=failed.
    if not isinstance(image_input, dict):
        raise ValueError(f"image_input must be an object, got: {type(image_input).__name__}")
    # Contract-level validation up front: a malformed image_input is a caller
    # error (ValueError), not a vision-backend degradation.
    resolve_image_url(image_input)
    try:
        description, model = await describe_image(cfg, image_input)
        dsl = build_flow_card_dsl(description)
        rendered = dispatcher.render(dsl=dsl)
        html = rendered.get("html") or ""
        if not html:
            raise RuntimeError("visual dispatcher returned empty HTML")
        logger.info(
            "Vision chain ok: model=%s visual_type=%s valid=%s html_len=%d",
            model,
            rendered.get("visual_type"),
            rendered.get("valid"),
            len(html),
        )
        return html, {"vision_status": "ok", "vision_model": model}
    except Exception as exc:
        logger.error("Vision chain FAILED (artifact created with vision_status=failed): %s", exc)
        return VISION_FAILED_HTML, {
            "vision_status": "failed",
            "vision_error": str(exc)[:500],
        }


async def describe_image(cfg, image_input: dict) -> tuple[dict, str]:
    # Call the fusion-mlx VLM and return (structured description, model used).
    base_url = cfg.ai_base_url
    api_key = cfg.ai_api_key or None
    model = await resolve_vision_model(base_url, cfg.ai_vision_model, api_key)
    prompt = str(image_input.get("prompt") or "").strip() or VISION_PROMPT
    parts = build_image_parts(image_input, prompt)
    logger.info(
        "Vision describe: base_url=%s model=%s prompt_chars=%d", base_url, model, len(prompt)
    )
    text = await ai_client.chat(
        base_url,
        model,
        [{"role": "user", "content": parts}],
        timeout=cfg.ai_timeout,
        api_key=api_key,
        max_tokens=MAX_VISION_TOKENS,
    )
    if not text.strip():
        raise RuntimeError("VLM returned empty description")
    return parse_description(text), model
