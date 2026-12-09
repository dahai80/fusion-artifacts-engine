from pathlib import Path

import pytest

from fusion_artifacts_engine import office_api_client, office_ingest

SRC = Path(office_ingest.__file__)
CLIENT_SRC = Path(office_api_client.__file__)


def test_w7_no_local_ooxml_engines() -> None:
    # Gate 1 (plan 6.1): after the W6 cutover the engine must not carry a
    # second OOXML implementation - office-api is the single parse/write path.
    text = SRC.read_text(encoding="utf-8")
    for banned in ("import docx", "from docx", "import openpyxl", "from openpyxl",
                   "import pptx", "from pptx"):
        assert banned not in text, f"office_ingest.py must not import {banned}"


def test_w7_write_back_gated_on_outbox_env(monkeypatch: pytest.MonkeyPatch) -> None:
    # Gate 2: .outbox/ stays disabled unless explicitly enabled.
    monkeypatch.delenv("FUSION_OFFICE_OUTBOX_ENABLED", raising=False)
    assert office_ingest.write_back_enabled() is False
    monkeypatch.setenv("FUSION_OFFICE_OUTBOX_ENABLED", "1")
    assert office_ingest.write_back_enabled() is True


def test_w7_client_defaults_remote(monkeypatch: pytest.MonkeyPatch) -> None:
    # Gate 3: rollback switches exist but the default is the office-api path.
    monkeypatch.delenv("OFFICE_INGEST_MODE", raising=False)
    assert office_api_client.office_ingest_mode() == office_api_client.INGEST_MODE_REMOTE
    assert "import docx" not in CLIENT_SRC.read_text(encoding="utf-8")
