import json

import pytest

pytest.importorskip("docx")
pytest.importorskip("openpyxl")
pytest.importorskip("pptx")

from docx import Document

from fusion_artifacts_engine import office_api_client
from fusion_artifacts_engine.config import ArtifactEngineConfig
from fusion_artifacts_engine.engine import ArtifactEngine
from fusion_artifacts_engine.ipc_consumer import OfficeIPCConsumer
from fusion_artifacts_engine.office_ingest import maybe_write_back

# W6 cutover: office-api is the single parse/write engine. The in-process
# parse/regenerate tests retired with the local implementation; the parse
# contract lives in fusion-office (tests/test_ingest.py) and the client
# contract in tests/test_office_consolidation.py. What remains here is the
# consumer pipeline against a mocked office-api and the outbox gate.

FAKE_MD = "## Report\n\nintro paragraph\n\n### Findings\n\n| metric | value |\n"


def _make_docx(path):
    doc = Document()
    doc.add_heading("Report", level=1)
    doc.add_paragraph("intro paragraph")
    doc.add_heading("Findings", level=2)
    doc.save(str(path))


def _mock_extract(monkeypatch, markdown=FAKE_MD, sections=None):
    body = {
        "sections": sections if sections is not None else [{"section_id": "sec_x"}],
        "markdown": markdown,
        "doc_sha256": "0" * 64,
    }
    calls = []

    def fake(content, filename, stream=False, timeout=30.0):
        calls.append({"filename": filename, "stream": stream, "size": len(content)})
        return body

    monkeypatch.setattr(office_api_client, "extract_sections", fake)
    return calls


def _office_message(path, session="off-1", version=1, file=""):
    return {
        "target": {"Custom": "fusion-artifacts-engine"},
        "action": "save_artifact",
        "payload": {
            "source": "fusion-office",
            "title": "Q3 Report",
            "session": session,
            "version": version,
            "file_path": file or str(path),
        },
    }


def _consumer(tmp_path, engine):
    directory = tmp_path / "office-ipc"
    directory.mkdir(parents=True, exist_ok=True)
    return OfficeIPCConsumer(engine, directory, poll_interval=0.5), directory


def _engine(tmp_path):
    return ArtifactEngine(
        ArtifactEngineConfig(storage_root=tmp_path / "artifacts", ipc_enabled=False)
    )


def test_office_consumer_creates_markdown_artifact(tmp_path, monkeypatch):
    src = tmp_path / "report.docx"
    _make_docx(src)
    calls = _mock_extract(monkeypatch)
    engine = _engine(tmp_path)
    consumer, directory = _consumer(tmp_path, engine)
    (directory / "m1.json").write_text(json.dumps(_office_message(src)), encoding="utf-8")
    try:
        assert consumer.process_once() == 1
        assert calls and calls[0]["filename"] == "report.docx"
        artifacts, total = engine.storage.list_all_artifacts()
        assert total == 1
        art = artifacts[0]
        assert art.source_module == "fusion-office"
        assert art.type == "markdown"
        assert art.metadata["office_format"] == "docx"
        assert art.metadata["office_session"] == "off-1"
        content = engine.storage.get_version(art.id, 1).content
        assert content == FAKE_MD
        assert not list(directory.glob("*.json"))
        assert len(list((directory / ".processed").glob("*.json"))) == 1
    finally:
        engine.close()


def test_office_consumer_version_bump_and_skip(tmp_path, monkeypatch):
    src = tmp_path / "report.docx"
    _make_docx(src)
    src2 = tmp_path / "report2.docx"
    _make_docx(src2)
    _mock_extract(monkeypatch)
    engine = _engine(tmp_path)
    consumer, directory = _consumer(tmp_path, engine)
    try:
        (directory / "a.json").write_text(json.dumps(_office_message(src)), encoding="utf-8")
        assert consumer.process_once() == 1
        (directory / "dup.json").write_text(
            json.dumps(_office_message(src, version=1)), encoding="utf-8"
        )
        assert consumer.process_once() == 0
        (directory / "b.json").write_text(
            json.dumps(_office_message(src2, version=2)), encoding="utf-8"
        )
        assert consumer.process_once() == 1
        artifacts, _total = engine.storage.list_all_artifacts()
        assert len(artifacts) == 1
        assert artifacts[0].metadata["office_version"] == 2
        assert len(engine.storage.list_versions(artifacts[0].id)) == 2
    finally:
        engine.close()


def test_office_consumer_missing_file_fails(tmp_path):
    engine = _engine(tmp_path)
    consumer, directory = _consumer(tmp_path, engine)
    try:
        (directory / "x.json").write_text(
            json.dumps(_office_message(tmp_path / "nope.docx")), encoding="utf-8"
        )
        assert consumer.process_once() == 0
        assert len(list((directory / ".failed").glob("*.json"))) == 1
        _artifacts, total = engine.storage.list_all_artifacts()
        assert total == 0
    finally:
        engine.close()


def test_office_consumer_local_mode_refused(tmp_path, monkeypatch):
    # W6: the in-process parser is deleted; OFFICE_INGEST_MODE=local must fail
    # loudly instead of silently degrading.
    src = tmp_path / "report.docx"
    _make_docx(src)
    monkeypatch.setenv("OFFICE_INGEST_MODE", "local")
    engine = _engine(tmp_path)
    consumer, directory = _consumer(tmp_path, engine)
    try:
        (directory / "m.json").write_text(json.dumps(_office_message(src)), encoding="utf-8")
        assert consumer.process_once() == 0
        assert len(list((directory / ".failed").glob("*.json"))) == 1
        _artifacts, total = engine.storage.list_all_artifacts()
        assert total == 0
    finally:
        engine.close()


def test_office_consumer_unsupported_format_fails(tmp_path, monkeypatch):
    src = tmp_path / "notes.txt"
    src.write_text("hello", encoding="utf-8")
    _mock_extract(monkeypatch)
    engine = _engine(tmp_path)
    consumer, directory = _consumer(tmp_path, engine)
    try:
        (directory / "t.json").write_text(json.dumps(_office_message(src)), encoding="utf-8")
        assert consumer.process_once() == 0
        assert len(list((directory / ".failed").glob("*.json"))) == 1
    finally:
        engine.close()


def test_office_config_env(monkeypatch, tmp_path):
    monkeypatch.setenv("FUSION_OFFICE_DATA_DIR", str(tmp_path / "off"))
    config = ArtifactEngineConfig(storage_root=tmp_path / "artifacts")
    assert config.ipc_office_path == tmp_path / "off" / "fusion-artifacts-engine"
    assert config.ipc_office_outbox_path == tmp_path / "off" / "fusion-artifacts-engine" / ".outbox"


def test_office_config_yaml_dir(tmp_path):
    config = ArtifactEngineConfig(
        storage_root=tmp_path / "artifacts", ipc_office_dir=str(tmp_path / "custom")
    )
    assert config.ipc_office_path == tmp_path / "custom"


async def test_write_back_disabled_by_default(tmp_path):
    # W6: .outbox/ export is opt-in (FUSION_OFFICE_OUTBOX_ENABLED=1).
    engine = ArtifactEngine(
        ArtifactEngineConfig(
            storage_root=tmp_path / "artifacts",
            ipc_enabled=False,
            ipc_office_dir=str(tmp_path / "office-ipc-out"),
        )
    )
    try:
        artifact, _v, _ref = await engine.create_external_artifact(
            "fusion-office",
            "wb-0",
            "Deck",
            "markdown",
            FAKE_MD,
            metadata={"office_format": "pptx", "office_session": "wb-0", "office_version": 1},
        )
        assert maybe_write_back(engine, artifact, 1) is None
        assert not engine.config.ipc_office_outbox_path.exists()
    finally:
        engine.close()


async def test_write_back_enabled_uses_office_api(tmp_path, monkeypatch):
    engine = ArtifactEngine(
        ArtifactEngineConfig(
            storage_root=tmp_path / "artifacts",
            ipc_enabled=False,
            ipc_office_dir=str(tmp_path / "office-ipc-out"),
        )
    )
    monkeypatch.setenv("FUSION_OFFICE_OUTBOX_ENABLED", "1")
    sent = {}

    def fake_write(fmt, markdown, timeout=30.0):
        sent["fmt"] = fmt
        sent["markdown"] = markdown
        return b"remote-pptx-bytes"

    monkeypatch.setattr(office_api_client, "write_markdown", fake_write)
    try:
        artifact, _v, _ref = await engine.create_external_artifact(
            "fusion-office",
            "wb-1",
            "Deck",
            "markdown",
            FAKE_MD,
            metadata={"office_format": "pptx", "office_session": "wb-1", "office_version": 1},
        )
        out = maybe_write_back(engine, artifact, 1)
        assert out is not None
        assert sent == {"fmt": "pptx", "markdown": FAKE_MD}
        path = engine.config.ipc_office_outbox_path / f"{artifact.id}_v1.pptx"
        assert path.is_file()
        assert path.read_bytes() == b"remote-pptx-bytes"
    finally:
        engine.close()


async def test_write_back_skips_non_office(tmp_path):
    engine = ArtifactEngine(
        ArtifactEngineConfig(
            storage_root=tmp_path / "artifacts",
            ipc_enabled=False,
            ipc_office_dir=str(tmp_path / "office-ipc-out"),
        )
    )
    try:
        artifact, _v, _ref = await engine.create_artifact("s-x", "Plain", "markdown", "# hi")
        assert maybe_write_back(engine, artifact, 1) is None
        assert not engine.config.ipc_office_outbox_path.exists()
    finally:
        engine.close()
