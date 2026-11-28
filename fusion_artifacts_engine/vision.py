# Issue #142: image input for the artifact creation path. Calls the fusion-mlx
# VLM (OpenAI-compatible /v1/chat/completions with image_url content parts) and
# returns the description/extraction text for artifact.create_from_image.
import asyncio
import base64
import logging
from pathlib import Path

import httpx

logger = logging.getLogger(__name__)

DEFAULT_VLM_MODEL = "mlx-community/Qwen2.5-VL-7B-Instruct-4bit"


class VisionError(Exception):
    pass


def _to_data_url(image: str) -> str:
    # Accepts: data URL | bare base64 | http(s) URL | local file path.
    # Everything is normalized to a data URL so the VLM call never depends on
    # the mlx server being able to fetch remote URLs.
    if image.startswith("data:image/"):
        return image
    if image.startswith(("http://", "https://")):
        resp = httpx.get(image, timeout=30.0, follow_redirects=True)
        if resp.status_code >= 400:
            raise VisionError(f"image download failed: HTTP {resp.status_code}")
        mime = resp.headers.get("content-type", "image/png").split(";")[0]
        if not mime.startswith("image/"):
            raise VisionError(f"remote url is not an image: {mime}")
        b64 = base64.b64encode(resp.content).decode()
        return f"data:{mime};base64,{b64}"
    path = Path(image).expanduser()
    try:
        is_file = path.is_file()
    except OSError:
        # Long base64 blobs are not valid path names; os.stat raises
        # OSError[Errno 63] ("File name too long") instead of returning False.
        is_file = False
    if is_file:
        b64 = base64.b64encode(path.read_bytes()).decode()
        return f"data:image/png;base64,{b64}"
    try:
        base64.b64decode(image, validate=True)
    except Exception:
        # Not valid base64 and not an existing file/URL: a path-shaped input
        # that does not exist is almost always a caller passing a path relative
        # to ITS OWN working directory; the engine resolves local paths against
        # its process CWD. Say so loudly.
        raise VisionError(
            f"local image file not found: {image} (resolved relative to the "
            "engine process working directory, not the caller's)"
        )
    return f"data:image/png;base64,{image}"


async def describe_image(
    base_url: str,
    api_key: str,
    model: str,
    image: str,
    prompt: str,
    timeout: float,
    max_tokens: int = 1024,
) -> dict:
    data_url = await asyncio.to_thread(_to_data_url, image)
    used_model = model or DEFAULT_VLM_MODEL
    headers = {}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    messages = [
        {
            "role": "user",
            "content": [
                {"type": "image_url", "image_url": {"url": data_url}},
                {"type": "text", "text": prompt},
            ],
        }
    ]
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                f"{base_url.rstrip('/')}/v1/chat/completions",
                json={"model": used_model, "messages": messages, "max_tokens": max_tokens},
                headers=headers,
            )
    except httpx.HTTPError as e:
        logger.error("VLM request failed: base_url=%s model=%s err=%s", base_url, used_model, e)
        raise VisionError(f"VLM request failed: {e}") from e
    if resp.status_code >= 400:
        detail = resp.text[:300]
        logger.error("VLM HTTP %s: %s", resp.status_code, detail)
        raise VisionError(f"VLM HTTP {resp.status_code}: {detail}")
    try:
        text = resp.json()["choices"][0]["message"]["content"]
    except Exception as e:
        raise VisionError(f"unexpected VLM response shape: {e}") from e
    logger.info("VLM describe ok: model=%s chars=%d", used_model, len(text))
    return {"text": text, "model": used_model}
