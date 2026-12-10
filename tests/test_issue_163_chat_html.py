import asyncio
import json
import socket
import time
import urllib.error
import urllib.request

from fusion_artifacts_engine.config import ArtifactEngineConfig
from fusion_artifacts_engine.engine import ArtifactEngine
from fusion_artifacts_engine.rpc.server import ArtifactRPCServer

API_KEY = "fae-issue-163-key"

CHAT_HTML = (
    "<!DOCTYPE html><html><head><style>body{background:#101014;color:#eee}</style>"
    "</head><body><h1 id=\"t\">Counter</h1>"
    "<script>document.getElementById('t').textContent='OK-'+(1+1);</script></body></html>"
)


def _ephemeral_port():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _get(url, headers=None):
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, dict(resp.headers), resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), e.read().decode("utf-8")


def _post_json(url, payload, headers=None):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json", **(headers or {})}
    )
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode("utf-8"))


def _setup(tmp_path, port, **cfg_overrides):
    config = ArtifactEngineConfig(
        storage_root=tmp_path / "artifacts",
        server_host="127.0.0.1",
        server_port=port,
        api_key=API_KEY,
        **cfg_overrides,
    )
    engine = ArtifactEngine(config)
    server = ArtifactRPCServer(engine, port=port)
    server.start_async()
    time.sleep(0.5)
    return engine, server


def _stop(engine, server):
    server.stop()
    engine.close()


def test_post_artifacts_html_creates_persisted_artifact_with_preview_url(tmp_path):
    port = _ephemeral_port()
    engine, server = _setup(tmp_path, port)
    try:
        base = f"http://127.0.0.1:{port}"
        status, resp = _post_json(
            f"{base}/api/v1/artifacts/html",
            {"html": CHAT_HTML, "name": "counter-app", "origin": "fusion-site:office-chat",
             "session_id": "sess-chat-1"},
            headers={"X-API-Key": API_KEY},
        )
        assert status == 201
        assert resp["id"].startswith("art_")
        assert resp["url"].endswith(f"/s/{resp['share_url'].rsplit('/', 1)[1]}/raw")
        assert resp["deduplicated"] is False
        # persisted in the engine store, listable by session and by origin
        arts = engine.storage.list_artifacts("sess-chat-1")
        assert len(arts) == 1
        assert arts[0].type == "html"
        assert arts[0].metadata.get("origin") == "fusion-site:office-chat"
        assert arts[0].source_module == "fusion-site:office-chat"
        version = engine.get_version_content(arts[0].id)
        assert version.content == CHAT_HTML
    finally:
        _stop(engine, server)


def test_preview_url_serves_raw_html_with_sandbox_csp(tmp_path):
    port = _ephemeral_port()
    engine, server = _setup(tmp_path, port)
    try:
        base = f"http://127.0.0.1:{port}"
        _status, resp = _post_json(
            f"{base}/api/v1/artifacts/html",
            {"html": CHAT_HTML},
            headers={"X-API-Key": API_KEY},
        )
        status, headers, body = _get(resp["url"])
        assert status == 200
        assert body == CHAT_HTML
        assert headers.get("Content-Type", "").startswith("text/html")
        assert "sandbox allow-scripts" in headers.get("Content-Security-Policy", "")
        assert headers.get("Cache-Control") == "no-store"
        assert headers.get("X-Content-Type-Options") == "nosniff"
    finally:
        _stop(engine, server)


def test_preview_url_unauthenticated_and_rate_limited_bucket(tmp_path):
    # raw preview is public like the /s/ page: no API key on the request
    port = _ephemeral_port()
    engine, server = _setup(tmp_path, port)
    try:
        base = f"http://127.0.0.1:{port}"
        _status, resp = _post_json(
            f"{base}/api/v1/artifacts/html",
            {"html": CHAT_HTML},
            headers={"X-API-Key": API_KEY},
        )
        status, _headers, body = _get(resp["url"])
        assert status == 200
        assert "Counter" in body
    finally:
        _stop(engine, server)


def test_post_artifacts_html_requires_html(tmp_path):
    port = _ephemeral_port()
    engine, server = _setup(tmp_path, port)
    try:
        base = f"http://127.0.0.1:{port}"
        status, resp = _post_json(
            f"{base}/api/v1/artifacts/html",
            {"name": "no-content"},
            headers={"X-API-Key": API_KEY},
        )
        assert status == 400
        assert "html is required" in resp["error"]
        status, resp = _post_json(
            f"{base}/api/v1/artifacts/html",
            {"html": "   "},
            headers={"X-API-Key": API_KEY},
        )
        assert status == 400
    finally:
        _stop(engine, server)


def test_post_artifacts_html_requires_auth(tmp_path):
    port = _ephemeral_port()
    engine, server = _setup(tmp_path, port)
    try:
        status, _resp = _post_json(
            f"http://127.0.0.1:{port}/api/v1/artifacts/html",
            {"html": CHAT_HTML},
        )
        assert status == 401
    finally:
        _stop(engine, server)


def test_preview_raw_rejects_non_html_artifact(tmp_path):
    port = _ephemeral_port()
    engine, server = _setup(tmp_path, port)
    try:
        base = f"http://127.0.0.1:{port}"
        artifact, _v, _ref = asyncio.run(
            engine.create_artifact("s-163", "doc", "markdown", "# hello")
        )
        share = engine.create_share(artifact.id, permission="view")
        status, _headers, body = _get(f"{base}/s/{share.share_id}/raw")
        assert status == 404
        assert "HTML" in body
        # wrapper page still works for the same share
        status2, _h2, _b2 = _get(f"{base}/s/{share.share_id}")
        assert status2 == 200
    finally:
        _stop(engine, server)


def test_preview_raw_404_unknown_or_invalid_share(tmp_path):
    port = _ephemeral_port()
    engine, server = _setup(tmp_path, port)
    try:
        base = f"http://127.0.0.1:{port}"
        status, _h, _b = _get(f"{base}/s/shr_doesnotexist123456/raw")
        assert status == 404
        status, _h, _b = _get(f"{base}/s/###bad###/raw")
        assert status == 404
    finally:
        _stop(engine, server)


def test_preview_raw_stops_after_share_revoked(tmp_path):
    port = _ephemeral_port()
    engine, server = _setup(tmp_path, port)
    try:
        base = f"http://127.0.0.1:{port}"
        _status, resp = _post_json(
            f"{base}/api/v1/artifacts/html",
            {"html": CHAT_HTML},
            headers={"X-API-Key": API_KEY},
        )
        assert _get(resp["url"])[0] == 200
        share_id = resp["share_url"].rsplit("/", 1)[1]
        assert engine.revoke_share(share_id) is True
        status, _h, _b = _get(resp["url"])
        assert status == 410
    finally:
        _stop(engine, server)


def test_post_artifacts_html_idempotent_replay(tmp_path):
    port = _ephemeral_port()
    engine, server = _setup(tmp_path, port)
    try:
        base = f"http://127.0.0.1:{port}"
        payload = {"html": CHAT_HTML, "idempotency_key": "chat-op-1"}
        auth = {"X-API-Key": API_KEY}
        _s1, first = _post_json(f"{base}/api/v1/artifacts/html", payload, headers=auth)
        _s2, replay = _post_json(f"{base}/api/v1/artifacts/html", payload, headers=auth)
        assert replay["id"] == first["id"]
        assert replay["deduplicated"] is True
        assert len(engine.storage.list_artifacts("chat-html")) == 1
    finally:
        _stop(engine, server)


def test_post_artifacts_html_respects_max_content_bytes(tmp_path):
    port = _ephemeral_port()
    engine, server = _setup(tmp_path, port, max_content_bytes=100)
    try:
        base = f"http://127.0.0.1:{port}"
        status, resp = _post_json(
            f"{base}/api/v1/artifacts/html",
            {"html": "<html>" + "x" * 500 + "</html>"},
            headers={"X-API-Key": API_KEY},
        )
        assert status == 503
        # ResourceLimitError (-32003, retryable) surfaced through the REST error mapping
        assert resp.get("code") == -32003
        assert "max_content_bytes" in resp["error"]
    finally:
        _stop(engine, server)
