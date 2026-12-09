# W4 client for the office-api consolidation: pure stdlib (urllib) calls to
# office-api /v1 endpoints. Config is env-first so the consumer stays
# framework-free; retries use exponential backoff on transient errors.

from __future__ import annotations

import json
import logging
import os
import time
import urllib.error
import urllib.request

logger = logging.getLogger(__name__)

DEFAULT_OFFICE_API_URL = "http://127.0.0.1:11492"
MAX_RETRIES = 3
BACKOFF_BASE_S = 0.5

INGEST_MODE_LOCAL = "local"
INGEST_MODE_SHADOW = "shadow"
INGEST_MODE_REMOTE = "remote"


def office_api_url() -> str:
    return os.environ.get("FUSION_OFFICE_API_URL", DEFAULT_OFFICE_API_URL).rstrip("/")


def office_ingest_mode() -> str:
    # W6 cutover: remote is the default; shadow/local remain only as rollback
    # switches (local now refuses loudly in the consumer).
    mode = os.environ.get("OFFICE_INGEST_MODE", INGEST_MODE_REMOTE).lower()
    if mode not in (INGEST_MODE_LOCAL, INGEST_MODE_SHADOW, INGEST_MODE_REMOTE):
        logger.warning("invalid OFFICE_INGEST_MODE %r, falling back to remote", mode)
        return INGEST_MODE_REMOTE
    return mode


def _post(url: str, body: bytes, content_type: str, timeout: float) -> bytes:
    headers = {"Content-Type": content_type}
    api_key = os.environ.get("FUSION_OFFICE_API_KEY", "")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    last_error: Exception | None = None
    for attempt in range(1, MAX_RETRIES + 1):
        request = urllib.request.Request(url, data=body, headers=headers, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                return response.read()
        except urllib.error.HTTPError as e:
            # 4xx (except 429) are permanent: the caller's input is the problem.
            if e.code < 500 and e.code != 429:
                raise RuntimeError(f"office-api {url} returned {e.code}: {e.read()[:200]}") from e
            last_error = e
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last_error = e
        if attempt < MAX_RETRIES:
            backoff = BACKOFF_BASE_S * (2 ** (attempt - 1))
            logger.warning(
                "office-api call %s failed (attempt %d/%d): %s; retrying in %.1fs",
                url,
                attempt,
                MAX_RETRIES,
                last_error,
                backoff,
            )
            time.sleep(backoff)
    raise RuntimeError(f"office-api {url} failed after {MAX_RETRIES} retries: {last_error}")


def extract_sections(content: bytes, filename: str, stream: bool = False, timeout: float = 30.0):
    # Returns the sync JSON body ({sections, doc_sha256}) as a dict. For
    # >50MB files callers must pass stream=True; streaming consumption of the
    # NDJSON line protocol lives in extract_sections_stream.
    boundary = "officeapi-ingest-boundary"
    payload = _multipart(boundary, [("stream", "true" if stream else "false")], filename, content)
    raw = _post(
        f"{office_api_url()}/v1/ingest/extract-sections",
        payload,
        f"multipart/form-data; boundary={boundary}",
        timeout,
    )
    return json.loads(raw.decode("utf-8"))


def extract_sections_stream(content: bytes, filename: str, timeout: float = 60.0):
    # Yields (section_dict | summary_dict) line by line. Any malformed line is
    # a hard failure (fail loudly, never swallow rows - plan 4.6).
    boundary = "officeapi-ingest-boundary"
    payload = _multipart(boundary, [("stream", "true")], filename, content)
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    api_key = os.environ.get("FUSION_OFFICE_API_KEY", "")
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    request = urllib.request.Request(
        f"{office_api_url()}/v1/ingest/extract-sections",
        data=payload,
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for line in response:
            stripped = line.strip()
            if not stripped:
                continue
            yield json.loads(stripped.decode("utf-8"))


def write_markdown(fmt: str, markdown: str, timeout: float = 30.0) -> bytes:
    # Markdown -> binary write-back via office-api (/v1/{fmt}/write). Returns
    # the binary content; response headers (sha, artifact id) are not needed
    # by the write-back path.
    form = f'--b\r\nContent-Disposition: form-data; name="markdown"\r\n\r\n{markdown}\r\n--b--\r\n'
    raw = _post(
        f"{office_api_url()}/v1/{fmt}/write",
        form.encode("utf-8"),
        "multipart/form-data; boundary=b",
        timeout,
    )
    return raw


def _multipart(
    boundary: str, fields: list[tuple[str, str]], filename: str, content: bytes
) -> bytes:
    parts: list[bytes] = []
    for name, value in fields:
        parts.append(
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'
            ).encode()
        )
    parts.append(
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            "Content-Type: application/octet-stream\r\n\r\n"
        ).encode()
    )
    parts.append(content)
    parts.append(f"\r\n--{boundary}--\r\n".encode())
    return b"".join(parts)
