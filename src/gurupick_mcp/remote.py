"""원격 HTTP MCP 전송(SSE / Streamable HTTP) 공통 유틸.

- `GURUPICK_TRANSPORT` = stdio(기본) | sse | streamable-http
- `GURUPICK_HOST` / `GURUPICK_PORT` (기본 127.0.0.1:8000)
- `GURUPICK_AUTH_TOKEN` 이 비어 있지 않으면 모든 HTTP 요청에
  `Authorization: Bearer <token>` 헤더를 요구합니다(헬스체크 `/healthz`는 예외).
- `/healthz` 는 서버·데이터 스냅샷 상태를 JSON으로 돌려줍니다.
"""

from __future__ import annotations

import hmac
import inspect
import json
import logging
import time
from typing import Any

from . import __version__, config, datasource
from .util import now_iso

logger = logging.getLogger("gurupick_mcp.remote")

TRANSPORTS = ("stdio", "sse", "streamable-http")
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000
HEALTHZ_PATH = "/healthz"
STREAMABLE_HTTP_PATH = "/mcp"
SSE_PATH = "/sse"
SSE_MESSAGE_PATH = "/messages/"

_RUNTIME: dict[str, Any] = {
    "transport": "stdio",
    "auth_enabled": False,
    "started_at": None,
    "started_at_epoch": None,
}


def set_runtime(transport: str = "stdio", auth_enabled: bool = False) -> None:
    """현재 프로세스가 어떤 전송·인증 설정으로 떠 있는지 기록(/healthz용)."""
    _RUNTIME.update(
        {
            "transport": transport,
            "auth_enabled": bool(auth_enabled),
            "started_at": now_iso(),
            "started_at_epoch": time.time(),
        }
    )


def runtime_info() -> dict[str, Any]:
    return dict(_RUNTIME)


def resolve_remote_config(
    cli_transport: str | None = None,
    cli_host: str | None = None,
    cli_port: int | str | None = None,
    env: dict[str, str] | None = None,
) -> dict[str, Any]:
    """CLI 인자 > 환경변수 > 기본값 순으로 원격 서버 설정을 확정한다.

    반환 dict에는 `auth_token`(비밀)이 들어 있으므로 출력·로그에는
    반드시 `public_view()`를 사용하세요.
    """
    env = config.load_env() if env is None else env

    raw_transport = (cli_transport or env.get("GURUPICK_TRANSPORT") or "stdio").strip().lower()
    if raw_transport not in TRANSPORTS:
        raise ValueError(
            f"지원하지 않는 transport '{raw_transport}'. 사용 가능: {', '.join(TRANSPORTS)}"
        )

    host = (cli_host or env.get("GURUPICK_HOST") or DEFAULT_HOST).strip() or DEFAULT_HOST

    raw_port: Any = cli_port if cli_port is not None else (env.get("GURUPICK_PORT") or DEFAULT_PORT)
    try:
        port = int(str(raw_port).strip())
    except (TypeError, ValueError):
        raise ValueError(f"잘못된 포트 값 '{raw_port}'. 1~65535 사이의 숫자여야 합니다.") from None
    if not (1 <= port <= 65535):
        raise ValueError(f"잘못된 포트 값 '{port}'. 1~65535 사이의 숫자여야 합니다.")

    token = (env.get("GURUPICK_AUTH_TOKEN") or "").strip()

    if raw_transport == "streamable-http":
        endpoint: str | None = STREAMABLE_HTTP_PATH
        message_path: str | None = None
    elif raw_transport == "sse":
        endpoint = SSE_PATH
        message_path = SSE_MESSAGE_PATH
    else:
        endpoint = None
        message_path = None

    return {
        "transport": raw_transport,
        "host": host,
        "port": port,
        "auth_enabled": bool(token),
        "auth_token": token or None,
        "healthz_path": HEALTHZ_PATH,
        "endpoint": endpoint,
        "sse_message_path": message_path,
    }


def public_view(cfg: dict[str, Any]) -> dict[str, Any]:
    """토큰을 제외한 출력용 설정."""
    return {k: v for k, v in cfg.items() if k != "auth_token"}


def health_payload(
    settings: config.Settings | None = None,
    transport: str | None = None,
    auth_enabled: bool | None = None,
) -> dict[str, Any]:
    """`/healthz` 응답 JSON — 서버 버전·전송·데이터 스냅샷 상태."""
    settings = settings or config.get_settings()
    runtime = runtime_info()
    transport = transport if transport is not None else runtime.get("transport")
    if auth_enabled is None:
        auth_enabled = bool(runtime.get("auth_enabled"))

    payload: dict[str, Any] = {
        "ok": False,
        "status": "degraded",
        "server": config.APP_NAME,
        "version": __version__,
        "time": now_iso(),
        "transport": transport,
        "auth_enabled": bool(auth_enabled),
        "healthz_path": HEALTHZ_PATH,
    }

    started_epoch = runtime.get("started_at_epoch")
    if started_epoch:
        payload["started_at"] = runtime.get("started_at")
        payload["uptime_sec"] = max(0, int(time.time() - float(started_epoch)))

    try:
        # 헬스체크는 네트워크를 쓰지 않는다(캐시·내장 스냅샷으로 즉시 응답).
        bundle = datasource.load_snapshot(settings, network=False)
        st = datasource.bundle_status(bundle, settings)
        data = st["data"]
        counts = data.get("counts") or {}
        payload["data"] = {
            "source": data.get("source"),
            "origins": data.get("origins"),
            "generatedAt": data.get("generatedAt"),
            "latestReportDate": data.get("latestReportDate"),
            "counts": counts,
            "warnings": data.get("warnings", [])[:5],
        }
        payload["ok"] = bool(counts.get("gurus13f")) and bool(counts.get("stocks"))
    except Exception as exc:  # noqa: BLE001
        payload["data"] = {"error": f"{type(exc).__name__}: {exc}"[:300]}

    payload["status"] = "ok" if payload["ok"] else "degraded"
    return payload


class BearerAuthMiddleware:
    """`Authorization: Bearer <token>` 검사(순수 ASGI 미들웨어, 추가 패키지 불필요)."""

    def __init__(
        self,
        app: Any,
        token: str,
        exempt_paths: tuple[str, ...] | list[str] = (HEALTHZ_PATH,),
    ) -> None:
        self.app = app
        self.token = (token or "").encode("utf-8")
        self.exempt_paths = frozenset(exempt_paths)

    async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
        if scope.get("type") != "http" or not self.token:
            await self.app(scope, receive, send)
            return
        if scope.get("path", "") in self.exempt_paths:
            await self.app(scope, receive, send)
            return

        header_value = ""
        for key, value in scope.get("headers") or []:
            if key.lower() == b"authorization":
                header_value = value.decode("latin-1")
                break

        scheme, _, credentials = header_value.partition(" ")
        authorized = scheme.strip().lower() == "bearer" and hmac.compare_digest(
            credentials.strip().encode("utf-8"), self.token
        )
        if authorized:
            await self.app(scope, receive, send)
            return

        body = json.dumps(
            {
                "ok": False,
                "error": "Unauthorized",
                "message": "Authorization: Bearer <GURUPICK_AUTH_TOKEN> 헤더가 필요합니다.",
            },
            ensure_ascii=False,
        ).encode("utf-8")
        await send(
            {
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json; charset=utf-8"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"www-authenticate", b"Bearer"),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})


def _allowed_hosts_security(env: dict[str, str]):
    """GURUPICK_ALLOWED_HOSTS(쉼표 구분)가 있으면 해당 Host만 허용하는 DNS 리바인딩 보호를 만든다."""
    raw = (env.get("GURUPICK_ALLOWED_HOSTS") or "").strip()
    if not raw:
        return None
    hosts = [h.strip() for h in raw.split(",") if h.strip()]
    if not hosts:
        return None
    try:
        from mcp.server.transport_security import TransportSecuritySettings
    except Exception:  # pragma: no cover - 아주 오래된 SDK
        return None
    origins = [f"http://{h}" for h in hosts] + [f"https://{h}" for h in hosts]
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=hosts,
        allowed_origins=origins,
    )


def _call_app_factory(factory: Any, host: str, transport_security: Any = None) -> Any:
    """mcp 2.x는 sse_app/streamable_http_app이 host 인자를 받고, 1.x는 받지 않는다."""
    try:
        params = inspect.signature(factory).parameters
    except (TypeError, ValueError):  # pragma: no cover - 내장 함수 등
        params = {}
    kwargs: dict[str, Any] = {}
    if "host" in params:
        kwargs["host"] = host
    if transport_security is not None and "transport_security" in params:
        kwargs["transport_security"] = transport_security
    return factory(**kwargs)


def build_http_app(
    server: Any,
    transport: str,
    host: str = DEFAULT_HOST,
    auth_token: str | None = None,
):
    """MCPServer(FastMCP)의 Starlette 앱을 만들고 Bearer 인증 미들웨어를 씌운다.

    server.mcp 를 그대로 넘기면 되고, 테스트에서는 TestClient(app)로 바로 호출할 수 있다.
    """
    security = _allowed_hosts_security(config.load_env())
    if transport == "sse":
        app = _call_app_factory(server.sse_app, host=host, transport_security=security)
    elif transport == "streamable-http":
        app = _call_app_factory(server.streamable_http_app, host=host, transport_security=security)
    else:
        raise ValueError(f"원격 HTTP 앱으로 만들 수 없는 transport: {transport!r}")

    token = (auth_token or "").strip()
    if token:
        app.add_middleware(BearerAuthMiddleware, token=token, exempt_paths=(HEALTHZ_PATH,))

    set_runtime(transport, bool(token))
    return app


def serve_http(app: Any, host: str, port: int, log_level: str = "info") -> None:
    """uvicorn으로 Starlette 앱 기동(mcp SDK가 uvicorn을 함께 설치한다)."""
    import uvicorn

    uvicorn.run(app, host=host, port=port, log_level=log_level)
