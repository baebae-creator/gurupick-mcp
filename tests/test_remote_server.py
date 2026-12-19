"""원격 HTTP MCP 서버 — transport 설정 · /healthz · Bearer 인증 · SSE/Streamable HTTP."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]

INIT_BODY = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "gurupick-test", "version": "1.0"},
    },
}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def _server():
    from gurupick_mcp import server

    return server


def _remote():
    from gurupick_mcp import remote

    return remote


def _test_client(app):
    from starlette.testclient import TestClient

    # host=127.0.0.1로 만든 앱은 SDK가 로컬 Host 헤더(127.0.0.1:*)를 검증하므로 base_url을 맞춘다.
    return TestClient(app, base_url="http://127.0.0.1:8000")


def test_resolve_remote_config_defaults_env_and_cli(monkeypatch):
    remote = _remote()
    cfg = remote.resolve_remote_config(env={})
    assert cfg["transport"] == "stdio"
    assert cfg["host"] == "127.0.0.1"
    assert cfg["port"] == 8000
    assert cfg["auth_enabled"] is False and cfg["auth_token"] is None
    assert cfg["endpoint"] is None and cfg["healthz_path"] == "/healthz"

    env = {
        "GURUPICK_TRANSPORT": "sse",
        "GURUPICK_HOST": "0.0.0.0",
        "GURUPICK_PORT": "9100",
        "GURUPICK_AUTH_TOKEN": "secret-token-xyz",
    }
    cfg = remote.resolve_remote_config(env=env)
    assert cfg["transport"] == "sse"
    assert cfg["host"] == "0.0.0.0" and cfg["port"] == 9100
    assert cfg["auth_enabled"] is True and cfg["auth_token"] == "secret-token-xyz"
    assert cfg["endpoint"] == "/sse" and cfg["sse_message_path"] == "/messages/"
    pub = remote.public_view(cfg)
    assert "auth_token" not in pub and pub["auth_enabled"] is True

    cfg = remote.resolve_remote_config("streamable-http", "127.0.0.1", 9200, env=env)
    assert cfg["transport"] == "streamable-http"
    assert cfg["host"] == "127.0.0.1" and cfg["port"] == 9200
    assert cfg["endpoint"] == "/mcp" and cfg["sse_message_path"] is None

    with pytest.raises(ValueError):
        remote.resolve_remote_config("websocket", env=env)
    with pytest.raises(ValueError):
        remote.resolve_remote_config(cli_port="not-a-port", env=env)
    with pytest.raises(ValueError):
        remote.resolve_remote_config(cli_port=70000, env=env)


def test_build_http_app_rejects_stdio():
    remote = _remote()
    with pytest.raises(ValueError):
        remote.build_http_app(_server().mcp, "stdio")


def test_healthz_and_bearer_auth_streamable_http():
    srv, remote = _server(), _remote()
    app = remote.build_http_app(srv.mcp, "streamable-http", host="127.0.0.1", auth_token="test-token-123")

    with _test_client(app) as client:
        # 헬스체크는 인증 없이 200 JSON
        res = client.get("/healthz")
        assert res.status_code == 200, res.text[:300]
        data = res.json()
        assert data["ok"] is True and data["status"] == "ok"
        assert data["server"] == "gurupick-mcp"
        assert data["version"] == "1.0.0"
        assert data["transport"] == "streamable-http"
        assert data["auth_enabled"] is True
        assert data["data"]["counts"]["gurus13f"] == 83
        assert data["data"]["counts"]["stocks"] == 700
        assert data["data"]["source"] in ("bundled", "cache", "cache-stale", "local", "live")

        # 인증 없음 → 401
        res = client.post("/mcp", json=INIT_BODY)
        assert res.status_code == 401
        assert res.headers.get("www-authenticate") == "Bearer"
        assert res.json()["ok"] is False

        # 잘못된 토큰 / 다른 스킴 → 401
        res = client.post("/mcp", json=INIT_BODY, headers={"Authorization": "Bearer wrong-token"})
        assert res.status_code == 401
        res = client.post("/mcp", json=INIT_BODY, headers={"Authorization": "Basic dGVzdC10b2tlbi0xMjM="})
        assert res.status_code == 401

        # 올바른 토큰 → MCP initialize 통과
        res = client.post(
            "/mcp",
            json=INIT_BODY,
            headers={"Authorization": "Bearer test-token-123", **MCP_HEADERS},
        )
        assert res.status_code == 200, res.text[:300]
        assert '"result"' in res.text and "gurupick" in res.text


def test_sse_app_healthz_and_bearer_auth():
    srv, remote = _server(), _remote()
    app = remote.build_http_app(srv.mcp, "sse", host="127.0.0.1", auth_token="test-token-123")

    with _test_client(app) as client:
        res = client.get("/healthz")
        assert res.status_code == 200
        assert res.json()["transport"] == "sse"

        assert client.get("/sse").status_code == 401
        assert client.post("/messages/?session_id=abc").status_code == 401


def test_remote_without_token_is_open_and_reports_auth_off():
    srv, remote = _server(), _remote()
    app = remote.build_http_app(srv.mcp, "streamable-http", host="0.0.0.0", auth_token=None)

    with _test_client(app) as client:
        health = client.get("/healthz").json()
        assert health["ok"] is True and health["auth_enabled"] is False

        res = client.post("/mcp", json=INIT_BODY, headers=MCP_HEADERS)
        assert res.status_code == 200, res.text[:300]
        assert '"result"' in res.text


def test_healthz_returns_503_when_dataset_unavailable(monkeypatch):
    srv, remote = _server(), _remote()
    from gurupick_mcp import datasource

    def _boom(*_a, **_k):
        raise RuntimeError("스냅샷 고장")

    monkeypatch.setattr(datasource, "load_snapshot", _boom)
    app = remote.build_http_app(srv.mcp, "streamable-http", host="0.0.0.0", auth_token=None)
    with _test_client(app) as client:
        res = client.get("/healthz")
        assert res.status_code == 503
        data = res.json()
        assert data["ok"] is False and data["status"] == "degraded"
        assert "스냅샷 고장" in data["data"]["error"]


def test_cli_http_server_starts_and_serves_healthz(tmp_path):
    import socket
    import time
    import urllib.request

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])

    env = dict(os.environ)
    for k in list(env):
        if k.startswith("GURUPICK_"):
            env.pop(k, None)
    env.update(
        {
            "GURUPICK_ENV_FILE": str(tmp_path / ".env.test-isolated"),
            "GURUPICK_CACHE_DIR": str(tmp_path / "cache"),
            "GURUPICK_DATA_SOURCE": "bundled",
            "GURUPICK_OFFLINE": "1",
            "GURUPICK_AUTH_TOKEN": "live-test-token",
            "PYTHONPATH": str(REPO_ROOT / "src") + os.pathsep + env.get("PYTHONPATH", ""),
        }
    )
    proc = subprocess.Popen(
        [
            sys.executable, "-m", "gurupick_mcp.server",
            "--transport", "streamable-http", "--host", "127.0.0.1", "--port", str(port),
        ],
        cwd=str(REPO_ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        deadline = time.time() + 30
        data = None
        while time.time() < deadline:
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{port}/healthz", timeout=2) as res:
                    data = json.loads(res.read().decode("utf-8"))
                break
            except Exception:
                if proc.poll() is not None:
                    break
                time.sleep(0.3)
        assert data is not None, (proc.poll(), proc.stderr.read().decode("utf-8", "replace")[-500:] if proc.poll() is not None else "timeout")
        assert data["ok"] is True
        assert data["transport"] == "streamable-http"
        assert data["auth_enabled"] is True
        assert data["data"]["counts"]["gurus13f"] == 83
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
