import logging

logger = logging.getLogger(__name__)

# v0.7.0: fusion-office long-context ingest. Office files (docx/xlsx/pptx) are parsed
# into markdown with `#` headers — directly addressable by section_index (docx=heading
# levels, xlsx=worksheets, pptx=slides); patch/budget/references all go through the
# existing pipeline.
# Office consolidation W6 (issue dahai80/fusion-office#32, plan docs/optimize-6-all-1209.md):
# office-api (:11492) is the single OOXML parse/write engine. The in-process
# python-docx/openpyxl/python-pptx parse and regenerate paths are deleted; ingest and
# write-back both go through fusion_artifacts_engine.office_api_client. OFFICE_INGEST_MODE
# stays as a rollback switch (remote|shadow|local) but defaults to remote. The engine
# never overwrites the user's original file; write-back exports to .outbox/ only when
# FUSION_OFFICE_OUTBOX_ENABLED=1.

import os


def write_back_enabled() -> bool:
    return os.environ.get("FUSION_OFFICE_OUTBOX_ENABLED", "0") == "1"


def maybe_write_back(engine, artifact, version_num: int) -> str | None:
    # After patch/update, regenerate the office file per metadata.office_format via
    # office-api /v1/{fmt}/write into .outbox/. Failures only log and do not affect
    # the patch result itself. Disabled unless FUSION_OFFICE_OUTBOX_ENABLED=1.
    meta = (artifact.metadata or {}) if artifact is not None else {}
    fmt = meta.get("office_format")
    if fmt not in ("docx", "xlsx", "pptx"):
        return None
    if not write_back_enabled():
        logger.info(
            "office write-back skipped (outbox disabled) for %s v%d", artifact.id, version_num
        )
        return None
    version = engine.storage.get_version(artifact.id, version_num)
    if version is None:
        logger.warning("office write-back: version %s v%s not found", artifact.id, version_num)
        return None
    try:
        from fusion_artifacts_engine.office_api_client import write_markdown

        data = write_markdown(fmt, version.content)
    except Exception:  # noqa: BLE001
        logger.exception("office write-back failed for %s v%d", artifact.id, version_num)
        return None
    outbox = engine.config.ipc_office_outbox_path
    try:
        outbox.mkdir(parents=True, exist_ok=True)
        path = outbox / f"{artifact.id}_v{version_num}.{fmt}"
        path.write_bytes(data)
    except OSError as e:
        logger.error("office write-back export failed %s v%d: %s", artifact.id, version_num, e)
        return None
    logger.info("office write-back exported %s", path)
    return str(path)
