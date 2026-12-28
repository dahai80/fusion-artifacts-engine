import asyncio
import shutil
import tempfile
from pathlib import Path

import pytest

from fusion_artifacts_engine.config import ArtifactEngineConfig
from fusion_artifacts_engine.engine import ArtifactEngine
from fusion_artifacts_engine.rpc.errors import NotFoundError, RpcError
from fusion_artifacts_engine.rpc.methods import RPCHandler


@pytest.fixture
def handler():
    tmp = Path(tempfile.mkdtemp())
    engine = ArtifactEngine(
        ArtifactEngineConfig(storage_root=tmp / "artifacts", allow_no_auth=True)
    )
    h = RPCHandler(engine)

    async def _create(session_id):
        artifact, _, _ = await engine.create_artifact(
            session_id=session_id,
            name="a.py",
            artifact_type="code",
            content="x = 1",
        )
        return artifact

    artifact = asyncio.run(_create("owner_session"))
    yield h, engine, artifact.id
    engine.close()
    shutil.rmtree(tmp)


def test_record_and_list_round_trip(handler):
    h, _engine, artifact_id = handler
    out = asyncio.run(
        h._record_consumption(
            {
                "artifact_id": artifact_id,
                "consumer_session": "s2",
                "consumer_role": "coder",
                "via": "lookup_by_hash",
            }
        )
    )
    assert out["recorded"] is True
    consumers = asyncio.run(h._list_consumers({"artifact_id": artifact_id}))
    assert len(consumers["consumers"]) == 1
    rec = consumers["consumers"][0]
    assert rec["consumer_session"] == "s2"
    assert rec["consumer_role"] == "coder"
    assert rec["via"] == "lookup_by_hash"


def test_list_consumers_filters_non_consumption_events(handler):
    h, engine, artifact_id = handler
    asyncio.run(
        h._record_consumption(
            {"artifact_id": artifact_id, "consumer_session": "s2", "via": "get"}
        )
    )
    from fusion_artifacts_engine.models import ArtifactEvent

    engine.storage.save_event(
        ArtifactEvent(
            event_id="evt_other_1",
            artifact_id=artifact_id,
            session_id="owner_session",
            event_type="updated",
            payload={"field": "name"},
        )
    )
    events = engine.storage.list_events(artifact_id=artifact_id)[0]
    assert any(e.event_type != "consumed" for e in events)
    consumers = asyncio.run(h._list_consumers({"artifact_id": artifact_id}))
    assert all(c["via"] == "get" for c in consumers["consumers"])
    assert len(consumers["consumers"]) == 1


def test_list_consumers_newest_first(handler):
    h, _engine, artifact_id = handler
    for i in range(3):
        asyncio.run(
            h._record_consumption(
                {"artifact_id": artifact_id, "consumer_session": f"s{i}", "via": "get"}
            )
        )
    consumers = asyncio.run(h._list_consumers({"artifact_id": artifact_id}))
    sessions = [c["consumer_session"] for c in consumers["consumers"]]
    assert sessions == ["s2", "s1", "s0"]


def test_record_consumption_missing_artifact(handler):
    h, _engine, _ = handler
    with pytest.raises(NotFoundError):
        asyncio.run(
            h._record_consumption(
                {"artifact_id": "missing", "consumer_session": "s2", "via": "get"}
            )
        )


def test_record_consumption_invalid_via(handler):
    h, _engine, artifact_id = handler
    with pytest.raises(RpcError) as exc:
        asyncio.run(
            h._record_consumption(
                {"artifact_id": artifact_id, "consumer_session": "s2", "via": "teleport"}
            )
        )
    assert "via" in str(exc.value)


def test_record_consumption_missing_params(handler):
    h, _engine, artifact_id = handler
    for bad in ({}, {"artifact_id": artifact_id}, {"consumer_session": "s2"}):
        with pytest.raises(RpcError) as exc:
            asyncio.run(h._record_consumption(bad))
        assert exc.value.code == -32602


def test_event_owner_session_is_artifact_owner(handler):
    h, engine, artifact_id = handler
    asyncio.run(
        h._record_consumption(
            {"artifact_id": artifact_id, "consumer_session": "s2", "via": "remix"}
        )
    )
    events = [e for e in engine.storage.list_events(artifact_id=artifact_id)[0] if e.event_type == "consumed"]
    assert len(events) == 1
    assert events[0].session_id == "owner_session"
    assert events[0].payload["consumer_session"] == "s2"
