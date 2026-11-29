import shutil
import tempfile
from pathlib import Path

import pytest

from fusion_artifacts_engine.config import ArtifactEngineConfig
from fusion_artifacts_engine.engine import ArtifactEngine
from fusion_artifacts_engine.rpc.errors import RpcError
from fusion_artifacts_engine.rpc.methods import RPCHandler
from fusion_artifacts_engine.storage.sqlite_storage import SQLiteStorage


@pytest.fixture
def tmp_dir():
    d = Path(tempfile.mkdtemp())
    yield d
    shutil.rmtree(d)


@pytest.fixture
def engine(tmp_dir):
    cfg = ArtifactEngineConfig(storage_root=tmp_dir / "artifacts")
    eng = ArtifactEngine(cfg)
    yield eng
    eng.close()


@pytest.fixture
def storage():
    tmp = Path(tempfile.mkdtemp())
    s = SQLiteStorage(tmp / "test.db", tmp / "content")
    yield s
    s.close()
    shutil.rmtree(tmp)


async def _seed(engine, session_id, name, owner_user_id=None):
    art, _, _ = await engine.create_artifact(
        session_id, name, "code", f"content of {name}", owner_user_id=owner_user_id
    )
    return art


# ── storage: list_recycle accepts filters (issue #144 item 2) ──


def test_list_recycle_owner_filter(storage):
    import time

    from fusion_artifacts_engine.models import Artifact, ArtifactVersion

    now = time.time()
    for owner, aid in (("u1", "art_r1"), ("u2", "art_r2")):
        art = Artifact(
            id=aid,
            session_id="s",
            name=f"{aid}.py",
            type="code",
            current_version=1,
            summary="",
            created_at=now,
            updated_at=now,
            owner_user_id=owner,
        )
        ver = ArtifactVersion(
            artifact_id=aid, version_num=1, content="x", created_at=now, source="manual"
        )
        storage.save_artifact_and_version(art, ver)
        storage.delete_artifact(aid, soft_delete=True)

    arts, total = storage.list_recycle(filters={"owner_user_id": "u1"})
    assert total == 1
    assert arts[0].id == "art_r1"

    _arts2, total2 = storage.list_recycle(filters={"owner_user_id": "u2"})
    assert total2 == 1

    _arts3, total3 = storage.list_recycle()
    assert total3 == 2


def test_list_recycle_name_search_filter(storage, engine):
    import time

    from fusion_artifacts_engine.models import Artifact, ArtifactVersion

    now = time.time()
    for name in ("alpha_report.py", "beta_notes.py"):
        art = Artifact(
            id=f"art_{name.split('_')[0]}",
            session_id="s",
            name=name,
            type="code",
            current_version=1,
            summary="",
            created_at=now,
            updated_at=now,
        )
        ver = ArtifactVersion(
            artifact_id=art.id, version_num=1, content="x", created_at=now, source="manual"
        )
        storage.save_artifact_and_version(art, ver)
        storage.delete_artifact(art.id, soft_delete=True)

    arts, total = storage.list_recycle(filters={"name_search": "alpha"})
    assert total == 1
    assert arts[0].name == "alpha_report.py"


# ── storage: list_all owner filter regression (issue #144 item 1) ──


async def test_list_all_owner_user_id_filter(engine):
    await _seed(engine, "s1", "a_one.py", owner_user_id="u1")
    await _seed(engine, "s1", "a_two.py", owner_user_id="u2")
    arts, total = engine.list_all_artifacts(filters={"owner_user_id": "u1"})
    assert total == 1
    assert arts[0].name == "a_one.py"


# ── RPC: enforce_caller_scope derives owner from caller (issue #144 item 3) ──


async def test_list_all_enforce_caller_scope(engine):
    await _seed(engine, "s1", "mine.py", owner_user_id="u1")
    await _seed(engine, "s1", "theirs.py", owner_user_id="u2")
    handler = RPCHandler(engine)

    res = await handler.dispatch(
        "artifact.list_all",
        {"caller_user_id": "u1", "enforce_caller_scope": True},
    )
    names = [a["name"] for a in res["artifacts"]]
    assert names == ["mine.py"]
    assert res["total"] == 1

    # forged client-supplied owner filter is overridden by the caller identity
    res2 = await handler.dispatch(
        "artifact.list_all",
        {
            "caller_user_id": "u2",
            "enforce_caller_scope": True,
            "filters": {"owner_user_id": "u1"},
        },
    )
    assert [a["name"] for a in res2["artifacts"]] == ["theirs.py"]


async def test_list_recycle_enforce_caller_scope(engine):
    art1 = await _seed(engine, "s1", "mine.py", owner_user_id="u1")
    art2 = await _seed(engine, "s1", "theirs.py", owner_user_id="u2")
    engine.delete_artifact(art1.id, soft_delete=True)
    engine.delete_artifact(art2.id, soft_delete=True)
    handler = RPCHandler(engine)

    res = await handler.dispatch(
        "artifact.list_recycle",
        {"caller_user_id": "u2", "enforce_caller_scope": True},
    )
    assert [a["name"] for a in res["artifacts"]] == ["theirs.py"]

    res2 = await handler.dispatch(
        "artifact.list_recycle",
        {"filters": {"owner_user_id": "u1"}},
    )
    assert [a["name"] for a in res2["artifacts"]] == ["mine.py"]


async def test_enforce_caller_scope_without_caller_rejected(engine):
    handler = RPCHandler(engine)
    for method in ("artifact.list_all", "artifact.list_recycle"):
        with pytest.raises(RpcError) as exc:
            await handler.dispatch(method, {"enforce_caller_scope": True})
        assert exc.value.code == -32602
        assert "caller_user_id" in exc.value.message


async def test_list_recycle_backward_compat_no_filters(engine):
    art = await _seed(engine, "s1", "plain.py")
    engine.delete_artifact(art.id, soft_delete=True)
    handler = RPCHandler(engine)
    res = await handler.dispatch("artifact.list_recycle", {"page": 1, "page_size": 10})
    assert res["total"] == 1
    assert [a["name"] for a in res["artifacts"]] == ["plain.py"]
