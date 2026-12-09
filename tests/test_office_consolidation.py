from __future__ import annotations

import hashlib
import urllib.error
from pathlib import Path
from types import SimpleNamespace

import pytest

from fusion_artifacts_engine import office_api_client as client
from fusion_artifacts_engine import office_ingest


def test_mode_env_parsing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(client, "office_api_url", lambda: client.DEFAULT_OFFICE_API_URL)
    monkeypatch.delenv("OFFICE_INGEST_MODE", raising=False)
    assert client.office_ingest_mode() == client.INGEST_MODE_LOCAL
    monkeypatch.setenv("OFFICE_INGEST_MODE", "shadow")
    assert client.office_ingest_mode() == client.INGEST_MODE_SHADOW
    monkeypatch.setenv("OFFICE_INGEST_MODE", "bogus")
    assert client.office_ingest_mode() == client.INGEST_MODE_LOCAL


def test_post_retries_transient_then_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    attempts: list[int] = []

    class FakeResponse:
        def __init__(self, body: bytes) -> None:
            self._body = body

        def __enter__(self) -> FakeResponse:
            return self

        def __exit__(self, *args) -> None:
            return None

        def read(self) -> bytes:
            return self._body

    def fake_urlopen(request, timeout):
        attempts.append(1)
        if len(attempts) < 3:
            raise urllib.error.URLError("connection reset")
        return FakeResponse(b"ok-bytes")

    monkeypatch.setattr(client.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(client.time, "sleep", lambda s: None)
    assert client._post("http://x/", b"{}", "application/json", 1.0) == b"ok-bytes"
    assert len(attempts) == 3


def test_post_4xx_is_permanent(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError("http://x/", 422, "invalid", {}, None)

    monkeypatch.setattr(client.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="422"):
        client._post("http://x/", b"{}", "application/json", 1.0)


def test_post_exhausts_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_urlopen(request, timeout):
        raise urllib.error.URLError("down")

    monkeypatch.setattr(client.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.setattr(client.time, "sleep", lambda s: None)
    with pytest.raises(RuntimeError, match="failed after 3 retries"):
        client._post("http://x/", b"{}", "application/json", 1.0)


def _fake_engine(tmp_path: Path, content: str) -> SimpleNamespace:
    return SimpleNamespace(
        storage=SimpleNamespace(
            get_version=lambda artifact_id, v: SimpleNamespace(content=content)
        ),
        config=SimpleNamespace(ipc_office_outbox_path=tmp_path),
    )


def _artifact() -> SimpleNamespace:
    return SimpleNamespace(id="art_x", metadata={"office_format": "xlsx"})


def test_write_back_remote_uses_office_api(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OFFICE_INGEST_MODE", "remote")
    sent: dict = {}

    def fake_write(fmt: str, markdown: str, timeout: float = 30.0) -> bytes:
        sent["fmt"] = fmt
        sent["markdown"] = markdown
        return b"remote-xlsx-bytes"

    monkeypatch.setattr(client, "write_markdown", fake_write)
    result = office_ingest.maybe_write_back(_fake_engine(tmp_path, "# v"), _artifact(), 2)
    assert result is not None
    assert sent == {"fmt": "xlsx", "markdown": "# v"}
    assert Path(result).read_bytes() == b"remote-xlsx-bytes"


def test_write_back_shadow_logs_divergence_but_writes_local(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OFFICE_INGEST_MODE", "shadow")
    monkeypatch.setattr(client, "write_markdown", lambda fmt, md, timeout=30.0: b"DIFFERENT")
    result = office_ingest.maybe_write_back(
        _fake_engine(tmp_path, "## S\n\n| a | 1 |"), _artifact(), 1
    )
    assert result is not None
    assert Path(result).read_bytes() != b"DIFFERENT"


def test_write_back_shadow_match_still_local_bytes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OFFICE_INGEST_MODE", "shadow")
    local = office_ingest.markdown_to_xlsx("## S\n\n| a | 1 |")
    monkeypatch.setattr(client, "write_markdown", lambda fmt, md, timeout=30.0: local)
    result = office_ingest.maybe_write_back(
        _fake_engine(tmp_path, "## S\n\n| a | 1 |"), _artifact(), 1
    )
    assert result is not None
    assert (
        hashlib.sha256(Path(result).read_bytes()).hexdigest() == hashlib.sha256(local).hexdigest()
    )


def test_write_back_non_office_format_noop(tmp_path: Path) -> None:
    artifact = SimpleNamespace(id="art_y", metadata={"office_format": "pdf"})
    assert office_ingest.maybe_write_back(_fake_engine(tmp_path, "# v"), artifact, 1) is None
