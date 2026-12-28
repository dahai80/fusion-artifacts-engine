import logging
import time

from fusion_artifacts_engine.models import ArtifactEvent

logger = logging.getLogger(__name__)

CONSUMED_EVENT_TYPE = "consumed"

VALID_VIA = ("lookup_by_hash", "get", "remix", "share", "other")


def record_consumption(
    engine,
    artifact_id: str,
    consumer_session: str,
    via: str = "other",
    consumer_role: str | None = None,
    content_hash: str | None = None,
    note: str | None = None,
) -> ArtifactEvent:
    # Omni-IO audit gap #3: consumer accounting ("who reused what") on top of
    # the existing event log — no schema change. Module-level to respect the
    # H7 engine.py size cap (long_context.py precedent).
    if via not in VALID_VIA:
        raise ValueError(f"invalid via: {via!r} (allowed: {', '.join(VALID_VIA)})")
    artifact = engine.storage.get_artifact(artifact_id)
    if artifact is None:
        raise ValueError(f"artifact not found: {artifact_id}")
    payload = {
        "consumer_session": consumer_session,
        "via": via,
    }
    if consumer_role:
        payload["consumer_role"] = consumer_role
    if content_hash:
        payload["content_hash"] = content_hash
    if note:
        payload["note"] = note
    event = ArtifactEvent(
        event_id=f"evt_{int(time.time() * 1000)}_{artifact_id[:8]}",
        artifact_id=artifact_id,
        session_id=artifact.session_id,
        event_type=CONSUMED_EVENT_TYPE,
        payload=payload,
        created_at=time.time(),
    )
    engine.storage.save_event(event)
    logger.info(
        "record_consumption: artifact=%s consumer_session=%s via=%s",
        artifact_id,
        consumer_session,
        via,
    )
    return event


def list_consumers(engine, artifact_id: str) -> list[dict]:
    events, _ = engine.storage.list_events(artifact_id=artifact_id, page_size=500)
    records = []
    for e in sorted(events, key=lambda x: x.created_at or 0, reverse=True):
        if e.event_type != CONSUMED_EVENT_TYPE:
            continue
        payload = e.payload or {}
        records.append(
            {
                "consumer_session": payload.get("consumer_session"),
                "consumer_role": payload.get("consumer_role"),
                "via": payload.get("via"),
                "content_hash": payload.get("content_hash"),
                "note": payload.get("note"),
                "event_id": e.event_id,
                "created_at": e.created_at,
            }
        )
    return records
