"""MCP 서버 등록·도구 호출·--check·--list-tools."""

from __future__ import annotations

import asyncio
import inspect
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from gurupick_mcp import config, server

REPO_ROOT = Path(__file__).resolve().parents[1]

TOOL_CALLS = {
    "list_gurus": {"limit": 2},
    "get_guru_portfolio": {"guru_id": "buffett", "limit": 2},
    "get_guru_moves": {"guru_id": "simons", "move_type": "new"},
    "search_ticker_gurus": {"query": "NVDA", "limit": 2},
    "get_insider_trades": {"side": "buy", "limit": 2},
    "get_activist_filings": {"limit": 2},
    "get_macro_pulse": {},
    "screen_conviction_picks": {"limit": 3},
    "get_data_status": {},
    "refresh_data": {},
}


def _sub_env(tmp_path: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    for k in list(env):
        if k.startswith("GURUPICK_"):
            env.pop(k, None)
    env["GURUPICK_ENV_FILE"] = str(tmp_path / ".env.test-isolated")
    env["GURUPICK_CACHE_DIR"] = str(tmp_path / "cache")
    env["GURUPICK_DATA_SOURCE"] = "bundled"
    env["GURUPICK_OFFLINE"] = "1"
    env["PYTHONPATH"] = str(REPO_ROOT / "src") + os.pathsep + env.get("PYTHONPATH", "")
    env.update(extra or {})
    return env


def test_required_tools_registered():
    names = server._list_tool_names()
    assert set(server.REQUIRED_TOOLS) <= set(names)
    assert set(server.EXTRA_TOOLS) <= set(names)
    assert len(names) == len(set(names)) == 10
    tools = server.mcp.list_tools()
    if not isinstance(tools, list):
        tools = asyncio.run(tools)
    assert {t.name for t in tools} == set(names)
    # 도구마다 설명과 입력 스키마가 있다
    for t in tools:
        assert t.description and len(t.description) > 20
        schema = getattr(t, "inputSchema", None) or getattr(t, "input_schema", None)
        assert isinstance(schema, dict)


@pytest.mark.parametrize("name", list(TOOL_CALLS))
def test_each_tool_callable_through_mcp_layer(name):
    result = server.mcp.call_tool(name, TOOL_CALLS[name])
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    text = result.content[0].text
    data = json.loads(text)
    assert data.get("ok") is True, f"{name}: {text[:300]}"


def test_server_tool_functions_return_json_strings():
    for name, args in TOOL_CALLS.items():
        fn = getattr(server, name)
        out = fn(**args)
        assert isinstance(out, str)
        data = json.loads(out)
        assert data["ok"] is True, name


def test_server_error_handling_returns_json_error():
    out = server.get_guru_portfolio("nobody-at-all")
    data = json.loads(out)
    assert data["ok"] is False and data["error"] == "guru_not_found"
    # 잘못된 타입도 예외로 터지지 않고 JSON 오류로
    out2 = server.list_gurus(limit="not-a-number")
    data2 = json.loads(out2)
    assert data2["ok"] is True  # limit 보정


def test_data_status_and_refresh_tools():
    status = json.loads(server.get_data_status())
    assert status["ok"] is True
    assert status["data"]["counts"]["gurus13f"] == 83
    assert status["tools"] and "list_gurus" in status["tools"]
    assert status["data"]["source"] == "bundled"

    refreshed = json.loads(server.refresh_data())
    assert refreshed["ok"] is True and refreshed["refreshed"] is True
    assert refreshed["data"]["counts"]["stocks"] == 700


def test_cli_check_success(tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "gurupick_mcp.server", "--check"],
        cwd=str(REPO_ROOT), env=_sub_env(tmp_path), capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["ok"] is True
    assert data["server"] == "gurupick-mcp"
    assert data["version"] == "1.0.0"
    assert data["supported_transports"] == ["stdio", "sse", "streamable-http"]
    assert data["tool_count"] == 10
    assert data["missing_required_tools"] == []
    assert set(server.REQUIRED_TOOLS) <= set(data["tools"])
    assert data["dataset"]["ok"] is True
    assert all(data["dataset"]["checks"].values())
    assert data["dataset"]["source"] == "bundled"
    assert data["dataset"]["counts"]["gurus13f"] == 83
    assert data["remote"]["transport"] == "stdio"


def test_cli_check_reports_remote_settings_and_hides_token(tmp_path):
    env = _sub_env(
        tmp_path,
        {
            "GURUPICK_TRANSPORT": "sse",
            "GURUPICK_HOST": "0.0.0.0",
            "GURUPICK_PORT": "9100",
            "GURUPICK_AUTH_TOKEN": "super-secret-token-value",
        },
    )
    proc = subprocess.run(
        [sys.executable, "-m", "gurupick_mcp.server", "--check"],
        cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert data["remote"]["transport"] == "sse"
    assert data["remote"]["host"] == "0.0.0.0" and data["remote"]["port"] == 9100
    assert data["remote"]["auth_enabled"] is True
    assert data["remote"]["endpoint"] == "/sse"
    assert "super-secret-token-value" not in proc.stdout

    # CLI 인자가 환경변수를 덮어쓴다
    proc2 = subprocess.run(
        [sys.executable, "-m", "gurupick_mcp.server", "--transport", "streamable-http", "--host", "127.0.0.1", "--port", "9200", "--check"],
        cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc2.returncode == 0, proc2.stderr
    data2 = json.loads(proc2.stdout)
    assert data2["remote"]["transport"] == "streamable-http"
    assert data2["remote"]["endpoint"] == "/mcp"
    assert data2["remote"]["port"] == 9200


def test_cli_check_rejects_bad_transport(tmp_path):
    env = _sub_env(tmp_path, {"GURUPICK_TRANSPORT": "websocket"})
    proc = subprocess.run(
        [sys.executable, "-m", "gurupick_mcp.server", "--check"],
        cwd=str(REPO_ROOT), env=env, capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 2
    assert "지원하지 않는 transport" in proc.stderr


def test_cli_list_tools(tmp_path):
    proc = subprocess.run(
        [sys.executable, "-m", "gurupick_mcp.server", "--list-tools"],
        cwd=str(REPO_ROOT), env=_sub_env(tmp_path), capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, proc.stderr
    data = json.loads(proc.stdout)
    assert set(server.REQUIRED_TOOLS) <= set(data["tools"])
