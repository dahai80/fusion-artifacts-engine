import shutil
import tempfile
import time
from pathlib import Path

import pytest

from fusion_artifacts_engine.models import Artifact
from fusion_artifacts_engine.storage.sqlite_storage import SQLiteStorage


@pytest.fixture
def storage():
    tmp = Path(tempfile.mkdtemp())
    s = SQLiteStorage(tmp / "meta.db", tmp / "content")
    yield s
    s.close()
    shutil.rmtree(tmp)


def _artifact(artifact_id, session_id, name="hello.py"):
    return Artifact(
        id=artifact_id,
        session_id=session_id,
        name=name,
        type="code",
        created_at=time.time(),
        updated_at=time.time(),
    )


def test_find_by_hash_cross_sessions(storage):
    storage.save_artifact(_artifact("art_a", "s1"))
    storage.save_artifact(_artifact("art_b", "s2"))
    storage.update_content_hash("art_a", "abc123")
    storage.update_content_hash("art_b", "abc123")
    found = storage.find_artifacts_by_content_hash("abc123")
    assert sorted(a.id for a in found) == ["art_a", "art_b"]


def test_find_by_hash_excludes_deleted_by_default(storage):
    storage.save_artifact(_artifact("art_a", "s1"))
    storage.update_content_hash("art_a", "abc123")
    storage.delete_artifact("art_a", soft_delete=True)
    assert storage.find_artifacts_by_content_hash("abc123") == []
    found = storage.find_artifacts_by_content_hash("abc123", include_deleted=True)
    assert [a.id for a in found] == ["art_a"]


def test_find_by_hash_empty_hash_returns_empty(storage):
    assert storage.find_artifacts_by_content_hash("") == []
    assert storage.find_artifacts_by_content_hash("   ") == []


def test_find_by_hash_no_match(storage):
    storage.save_artifact(_artifact("art_a", "s1"))
    storage.update_content_hash("art_a", "abc123")
    assert storage.find_artifacts_by_content_hash("zzzz") == []


def test_find_by_hash_respects_limit(storage):
    for i in range(5):
        storage.save_artifact(_artifact(f"art_{i}", "s1"))
        storage.update_content_hash(f"art_{i}", "same")
    found = storage.find_artifacts_by_content_hash("same", limit=3)
    assert len(found) == 3


def test_rpc_lookup_by_hash_end_to_end():
    import asyncio
    import shutil
    import tempfile
    from pathlib import Path

    from fusion_artifacts_engine.config import ArtifactEngineConfig
    from fusion_artifacts_engine.engine import ArtifactEngine
    from fusion_artifacts_engine.rpc.errors import RpcError
    from fusion_artifacts_engine.rpc.methods import RPCHandler

    tmp = Path(tempfile.mkdtemp())
    try:
        engine = ArtifactEngine(
            ArtifactEngineConfig(storage_root=tmp / "artifacts", allow_no_auth=True)
        )
        handler = RPCHandler(engine)

        async def _create():
            x = await engine.create_artifact(
                session_id="s1", name="a.py", artifact_type="code", content="x = 1"
            )
            y = await engine.create_artifact(
                session_id="s2", name="b.py", artifact_type="code", content="x = 1"
            )
            return x, y

        created = asyncio.run(_create())
        a_id, b_id = created[0][0].id, created[1][0].id
        engine.storage.update_content_hash(a_id, "deadbeef01")
        engine.storage.update_content_hash(b_id, "deadbeef01")

        out = asyncio.run(handler._lookup_by_hash({"content_hash": "deadbeef01"}))
        assert sorted(x["id"] for x in out["artifacts"]) == sorted([a_id, b_id])

        try:
            asyncio.run(handler._lookup_by_hash({}))
            raise AssertionError("expected RpcError")
        except RpcError as exc:
            assert "content_hash" in str(exc)
    finally:
        engine.close()
        shutil.rmtree(tmp)
