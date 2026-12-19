"""gurupick-mcp MCP 서버 (stdio 기본) — v1.0.0

구루픽(GuruPick) 공시·매크로 리서치 MCP — SEC 13F·Form 4·FRESH 13D·매크로 데이터를 MCP 도구로 노출합니다.

1) 구루·포트폴리오
   list_gurus · get_guru_portfolio · get_guru_moves
2) 종목·겹침·예상 평단가
   search_ticker_gurus
3) 내부자·행동주의·매크로·스크리닝
   get_insider_trades · get_activist_filings · get_macro_pulse · screen_conviction_picks
+ 데이터 상태
   get_data_status · refresh_data

실행:
  python -m gurupick_mcp.server            # MCP stdio 서버(기본)
  python -m gurupick_mcp.server --transport streamable-http --host 0.0.0.0 --port 8000
  python -m gurupick_mcp.server --transport sse --host 0.0.0.0 --port 8000
  python -m gurupick_mcp.server --check    # 기동·도구 등록·데이터 스냅샷 스모크 테스트(JSON 출력)
  python -m gurupick_mcp.server --list-tools

원격 HTTP 모드(환경변수로도 지정 가능: GURUPICK_TRANSPORT · GURUPICK_HOST · GURUPICK_PORT):
  - GURUPICK_AUTH_TOKEN 이 있으면 모든 요청에 Authorization: Bearer <토큰> 이 필요합니다.
  - GET /healthz 는 인증 없이 서버·데이터 스냅샷 상태 JSON을 돌려줍니다.

데이터: Guru 저장소의 공개 JSON(app/src/data)을 GitHub raw로 불러와 캐시하고,
오프라인·실패 시 패키지 내장 스냅샷(sample_data/)으로 폴백합니다.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from typing import Any, Optional

try:  # mcp 1.x (FastMCP)
    from mcp.server.fastmcp import FastMCP as _Server

    _MCP_MAJOR = 1
except Exception:  # pragma: no cover - mcp 2.x
    from mcp.server.mcpserver import MCPServer as _Server  # type: ignore

    _MCP_MAJOR = 2

from . import __version__, analytics, config, datasource, remote
from .util import to_json

mcp = _Server(
    "gurupick",
    instructions=(
        "구루픽(GuruPick) 공시·매크로 리서치 도구 모음입니다. "
        "① list_gurus 로 구루(헤지펀드 13F·Form 4 내부자) 목록을 보고, "
        "② get_guru_portfolio 로 그 구루의 최신 13F 보유종목·비중·예상 평단가를, get_guru_moves 로 신규 매수·비중 확대·전량 매도를 확인하고, "
        "③ search_ticker_gurus 로 특정 티커(티커·한글 이름 모두 가능)를 보유한 구루·겹침(Overlap)·예상 평단가·내부자 거래·13D 공시를 한 번에 조회합니다. "
        "④ get_insider_trades 는 Form 4 내부자 매수(P)·매도(S)를 필터링하고, get_activist_filings 는 FRESH 13D 행동주의 공시를, "
        "⑤ get_macro_pulse 는 연방기금·CPI·미국 2년물·FOMC 일정을 요약하며, "
        "⑥ screen_conviction_picks 는 복수 구루 중복 보유 + 내부자 장내 매수를 결합해 스크리닝합니다. "
        "모든 데이터는 공개 SEC 공시·공개 지표 기반이며 오프라인에서도 내장 스냅샷으로 동작합니다. 데이터 출처·기준일은 get_data_status 로 확인하세요."
    ),
)
try:  # mcp 2.x 는 version 인자를 받는다(mcp 1.x FastMCP 는 없음)
    mcp.version = __version__
except Exception:  # pragma: no cover
    pass


def _bundle() -> datasource.DataBundle:
    return datasource.load_snapshot(config.get_settings())


def _json(data: Any) -> str:
    return to_json(data)


def _run(fn, *args: Any, **kwargs: Any) -> str:
    try:
        return _json(fn(*args, **kwargs))
    except Exception as exc:  # noqa: BLE001
        return _json({"ok": False, "error": type(exc).__name__, "message": str(exc)[:800]})


@mcp.custom_route(remote.HEALTHZ_PATH, methods=["GET"])
async def healthz(request):  # noqa: ANN001, ANN201 - Starlette Request를 받아 Response를 돌려준다
    """원격 모드 헬스체크 — 서버·데이터 스냅샷 상태 JSON(인증 제외)."""
    from starlette.responses import JSONResponse

    payload = remote.health_payload()
    return JSONResponse(payload, status_code=200 if payload.get("ok") else 503)


# ===========================================================================
# 1) 구루·포트폴리오
# ===========================================================================
@mcp.tool()
def list_gurus(
    query: Optional[str] = None,
    sort: str = "rank",
    limit: int = 30,
    kind: str = "all",
) -> str:
    """구루 목록을 돌려줍니다(13F 헤지펀드 + Form 4 내부자 인물).

    Args:
        query: 이름·펀드명·id 부분 검색(예: "버핏", "berkshire", "버크셔").
        sort: rank(기본, 13F 순위) | cagr(공개 연평균 수익률) | totalValue(운용자산) | return13f(13F 계산 1년 수익률) | positions(종목 수) | name.
        limit: 최대 개수(기본 30, 최대 200).
        kind: all(기본) | 13f | form4(내부자만).
    """
    return _run(analytics.list_gurus, _bundle(), query=query, sort=sort, limit=limit, kind=kind)


@mcp.tool()
def get_guru_portfolio(
    guru_id: str,
    limit: int = 20,
    sort: str = "weight",
    change: Optional[str] = None,
    ticker: Optional[str] = None,
    include_sold_out: bool = True,
    sold_out_limit: int = 10,
) -> str:
    """구루의 최신 13F 보유종목·비중·예상 평단가(또는 Form 4 내부자 지분)를 돌려줍니다.

    Args:
        guru_id: 구루 id 또는 이름(예: "buffett", "버핏", "warren buffett"). list_gurus 로 확인.
        limit: 보유종목 최대 개수(기본 20, 최대 200).
        sort: weight(비중, 기본) | value(금액) | change(주식수 변화율) | estAvg(예상 평단가) | premium(현재가 괴리율).
        change: 보유 변화 필터 — new(신규) | increase(확대) | decrease(축소) | unchanged(유지).
        ticker: 특정 티커·발행사명으로 보유종목 필터(예: "NVDA").
        include_sold_out: 전량 매도(soldOut) 목록 포함 여부(기본 True).
        sold_out_limit: 전량 매도 목록 최대 개수.
    """
    return _run(
        analytics.get_guru_portfolio,
        _bundle(),
        guru_id=guru_id,
        limit=limit,
        sort=sort,
        change=change,
        ticker=ticker,
        include_sold_out=include_sold_out,
        sold_out_limit=sold_out_limit,
    )


@mcp.tool()
def get_guru_moves(
    guru_id: Optional[str] = None,
    move_type: str = "all",
    limit: int = 20,
    sort: Optional[str] = None,
) -> str:
    """신규 매수(new)·비중 확대(increase)·축소(decrease)·전량 매도(sold_out) 이동을 조회합니다.

    guru_id 를 주면 그 구루의 이동만, 비우면 전체 구루 시장 이동 리더보드(금액순)를 돌려줍니다.

    Args:
        guru_id: 구루 id 또는 이름. 비우면 전체 구루 시장 리더보드.
        move_type: all(기본) | new(신규 매수) | increase(비중 확대) | decrease(축소) | sold_out(전량 매도) | buy(new+increase).
        limit: 최대 개수(기본 20, 최대 200).
        sort: value(금액순, 기본) | delta(주식수 변화율순).
    """
    return _run(
        analytics.get_guru_moves,
        _bundle(),
        guru_id=guru_id,
        move_type=move_type,
        limit=limit,
        sort=sort,
    )


# ===========================================================================
# 2) 종목·겹침·예상 평단가
# ===========================================================================
@mcp.tool()
def search_ticker_gurus(
    query: str,
    limit: int = 15,
    include_insiders: bool = True,
    include_filings: bool = True,
    insider_days: int = 365,
) -> str:
    """특정 종목을 보유한 구루·겹침(Overlap)·예상 평단가·내부자 거래·13D 공시를 조회합니다.

    Args:
        query: 티커(예: "NVDA", "BRK.B") · CUSIP · 한글 이름("엔비디아") · 발행사명("nvidia").
        limit: 보유 구루 최대 개수(기본 15).
        include_insiders: Form 4 내부자 거래 요약·목록 포함(기본 True).
        include_filings: FRESH 13D/13G 공시 포함(기본 True).
        insider_days: 내부자 거래를 볼 최근 일수(기본 365, Form 4 데이터 최신 거래일 기준).
    """
    return _run(
        analytics.search_ticker_gurus,
        _bundle(),
        query=query,
        limit=limit,
        include_insiders=include_insiders,
        include_filings=include_filings,
        insider_days=insider_days,
    )


# ===========================================================================
# 3) 내부자·행동주의·매크로·스크리닝
# ===========================================================================
@mcp.tool()
def get_insider_trades(
    ticker: Optional[str] = None,
    guru_id: Optional[str] = None,
    side: str = "all",
    days: int = 180,
    limit: int = 25,
    include_derivative: bool = True,
) -> str:
    """Form 4 내부자(창업자·CEO·이사) 매매를 필터링해 돌려줍니다.

    Args:
        ticker: 티커 필터(예: "INTC", "NVDA"). 비우면 전체.
        guru_id: 내부자 id 또는 이름(예: "lipbu", "립부 탄"). 비우면 전체.
        side: all(기본) | buy(장내 매수 P) | sell(장내 매도 S) | award(보상) | tax(세금 원천징수) | gift(증여) | option(옵션 행사·전환) | disposal(처분).
        days: 최근 N일(기본 180, 데이터 최신 거래일 기준).
        limit: 최대 거래 건수(기본 25).
        include_derivative: 파생증권(옵션 등) 거래 포함(기본 True).
    """
    return _run(
        analytics.get_insider_trades,
        _bundle(),
        ticker=ticker,
        guru_id=guru_id,
        side=side,
        days=days,
        limit=limit,
        include_derivative=include_derivative,
    )


@mcp.tool()
def get_activist_filings(
    stance: str = "activist",
    days: int = 180,
    ticker: Optional[str] = None,
    guru_id: Optional[str] = None,
    limit: int = 20,
) -> str:
    """FRESH 13D — 행동주의(SC 13D/13D/A) 공시 피드를 돌려줍니다.

    Args:
        stance: activist(행동주의 13D, 기본) | passive(패시브 13G) | all.
        days: 최근 N일(기본 180, 데이터 최신 공시일 기준).
        ticker: 대상 티커·발행사명 필터(선택).
        guru_id: 공시 주체 구루 id 또는 이름 필터(선택).
        limit: 최대 개수(기본 20).
    """
    return _run(
        analytics.get_activist_filings,
        _bundle(),
        stance=stance,
        days=days,
        ticker=ticker,
        guru_id=guru_id,
        limit=limit,
    )


@mcp.tool()
def get_macro_pulse(
    include_fomc: bool = True,
    fomc_limit: int = 4,
) -> str:
    """주요 거시경제 지표 요약 — 연방기금 목표금리·미국 CPI·2년물 금리·FOMC 일정.

    Args:
        include_fomc: FOMC 일정 포함 여부(기본 True).
        fomc_limit: 돌려줄 FOMC 회의 개수(기본 4, 최대 20).
    """
    return _run(analytics.get_macro_pulse, _bundle(), include_fomc=include_fomc, fomc_limit=fomc_limit)


@mcp.tool()
def screen_conviction_picks(
    min_gurus: int = 3,
    require_insider_buy: bool = False,
    insider_days: int = 180,
    change: str = "buy",
    limit: int = 15,
) -> str:
    """복수 구루 중복 보유(Overlap) + 내부자 장내 매수(Form 4 P)를 결합한 컨빅션 스크리닝.

    Args:
        min_gurus: 최소 보유 구루 수(기본 3).
        require_insider_buy: True면 최근 내부자 장내 매수가 있는 종목만(기본 False).
        insider_days: 내부자 매수를 볼 최근 일수(기본 180).
        change: buy(매수 우위 또는 신규 매수, 기본) | new(신규 매수 구루만) | any(전체).
        limit: 최대 종목 수(기본 15).
    """
    return _run(
        analytics.screen_conviction_picks,
        _bundle(),
        min_gurus=min_gurus,
        require_insider_buy=require_insider_buy,
        insider_days=insider_days,
        change=change,
        limit=limit,
    )


# ===========================================================================
# 4) 데이터 상태
# ===========================================================================
@mcp.tool()
def get_data_status() -> str:
    """데이터 스냅샷 상태 — 출처(local/live/cache/bundled), 기준일, 종목·구루 수, 경고를 돌려줍니다."""
    try:
        settings = config.get_settings()
        bundle = datasource.load_snapshot(settings)
        payload = datasource.bundle_status(bundle, settings)
        payload["server"] = config.APP_NAME
        payload["version"] = __version__
        payload["tools"] = _list_tool_names()
        return _json(payload)
    except Exception as exc:  # noqa: BLE001
        return _json({"ok": False, "error": type(exc).__name__, "message": str(exc)[:800]})


@mcp.tool()
def refresh_data() -> str:
    """데이터를 강제로 다시 적재합니다(auto/live 면 GitHub raw에서 새로 내려받고, 오프라인이면 캐시·내장 스냅샷)."""
    try:
        settings = config.get_settings()
        bundle = datasource.refresh_snapshot(settings)
        payload = datasource.bundle_status(bundle, settings)
        payload["server"] = config.APP_NAME
        payload["version"] = __version__
        payload["refreshed"] = True
        return _json(payload)
    except Exception as exc:  # noqa: BLE001
        return _json({"ok": False, "error": type(exc).__name__, "message": str(exc)[:800]})


# ===========================================================================
# --check / main
# ===========================================================================
REQUIRED_TOOLS = [
    "list_gurus",
    "get_guru_portfolio",
    "get_guru_moves",
    "search_ticker_gurus",
    "get_insider_trades",
    "get_activist_filings",
    "get_macro_pulse",
    "screen_conviction_picks",
]
EXTRA_TOOLS = ["get_data_status", "refresh_data"]


def _list_tool_names() -> list[str]:
    import asyncio
    import inspect

    result = mcp.list_tools()
    if inspect.isawaitable(result):
        result = asyncio.run(result)
    return [t.name for t in result]


def _dataset_sanity(bundle: datasource.DataBundle) -> dict[str, Any]:
    counts = datasource.bundle_status(bundle)["data"]["counts"]
    macro = bundle.macro or {}
    macro_ok = all(isinstance(macro.get(k), dict) for k in ("fedFunds", "cpi", "treasury2y"))
    checks = {
        "gurus13f": counts.get("gurus13f", 0) > 0,
        "gurusWithHoldings": counts.get("gurusWithHoldings", 0) > 0,
        "form4Gurus": counts.get("form4Gurus", 0) > 0,
        "stocks": counts.get("stocks", 0) > 0,
        "overlap": counts.get("overlap", 0) > 0,
        "fresh13d": counts.get("fresh13d", 0) > 0,
        "macro": macro_ok,
    }
    return {"ok": all(checks.values()), "checks": checks}


def _check(remote_config: dict[str, Any] | None = None) -> int:
    """기동·등록 스모크 테스트: 모듈 import, 도구 등록, 데이터 스냅샷을 JSON으로 출력."""
    settings = config.get_settings()
    try:
        remote_cfg = remote_config or remote.resolve_remote_config()
    except ValueError as exc:
        print(
            json.dumps(
                {
                    "ok": False,
                    "server": config.APP_NAME,
                    "version": __version__,
                    "error": "InvalidRemoteConfig",
                    "message": str(exc),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return 1
    payload: dict[str, Any] = {
        "ok": False,
        "server": config.APP_NAME,
        "version": __version__,
        "mcp_sdk_major": _MCP_MAJOR,
        "python": sys.version.split()[0],
        "supported_transports": list(remote.TRANSPORTS),
        "remote": remote.public_view(remote_cfg),
        "settings": settings.public_view(),
        "tools": [],
    }
    try:
        names = _list_tool_names()
        # --check 는 네트워크를 쓰지 않는다(신선한 캐시 → 오래된 캐시 → 내장 스냅샷).
        bundle = datasource.load_snapshot(settings, network=False)
        status = datasource.bundle_status(bundle, settings)["data"]
        sanity = _dataset_sanity(bundle)
        missing = [t for t in REQUIRED_TOOLS if t not in names]
        payload.update(
            {
                "ok": not missing and bool(sanity["ok"]),
                "tools": names,
                "tool_count": len(names),
                "missing_required_tools": missing,
                "extra_tools": [t for t in names if t in EXTRA_TOOLS],
                "dataset": {
                    "ok": sanity["ok"],
                    "checks": sanity["checks"],
                    "source": status.get("source"),
                    "origins": status.get("origins"),
                    "generatedAt": status.get("generatedAt"),
                    "latestReportDate": status.get("latestReportDate"),
                    "counts": status.get("counts"),
                    "warnings": status.get("warnings", [])[:5],
                },
            }
        )
    except Exception as exc:  # noqa: BLE001
        payload["error"] = type(exc).__name__
        payload["message"] = str(exc)[:800]
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0 if payload.get("ok") else 1


def main(argv: list[str] | None = None) -> None:
    argv = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(
        prog=config.APP_NAME,
        description="gurupick-mcp MCP 서버 (stdio 기본 / sse / streamable-http)",
    )
    parser.add_argument("--check", action="store_true", help="기동·도구 등록·데이터 스냅샷 스모크 테스트 후 JSON 출력")
    parser.add_argument("--list-tools", action="store_true", help="등록된 도구 이름 출력")
    parser.add_argument(
        "--transport",
        choices=list(remote.TRANSPORTS),
        default=None,
        help="전송 방식: stdio(기본) | sse | streamable-http (미지정 시 env GURUPICK_TRANSPORT)",
    )
    parser.add_argument(
        "--host",
        default=None,
        help=f"원격 바인딩 호스트 (미지정 시 env GURUPICK_HOST, 기본 {remote.DEFAULT_HOST})",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=None,
        help=f"원격 포트 (미지정 시 env GURUPICK_PORT, 기본 {remote.DEFAULT_PORT})",
    )
    args, _unknown = parser.parse_known_args(argv)

    try:
        cfg = remote.resolve_remote_config(args.transport, args.host, args.port)
    except ValueError as exc:
        parser.error(str(exc))

    if args.check:
        raise SystemExit(_check(cfg))
    if args.list_tools:
        print(json.dumps({"tools": _list_tool_names()}, ensure_ascii=False, indent=2))
        return
    if cfg["transport"] == "stdio":
        # MCP stdio 서버 실행 (Claude Desktop / Claude Code / Cursor가 stdin·stdout 파이프로 연결)
        remote.set_runtime("stdio", False)
        mcp.run()
        return

    # 원격 HTTP MCP 서버 (SSE / Streamable HTTP)
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logger = logging.getLogger("gurupick_mcp.server")
    app = remote.build_http_app(
        mcp,
        cfg["transport"],
        host=cfg["host"],
        auth_token=cfg["auth_token"],
    )
    if cfg["auth_enabled"]:
        logger.info("Bearer 토큰 인증이 켜져 있습니다(GURUPICK_AUTH_TOKEN). /healthz는 인증 없이 열려 있습니다.")
    else:
        logger.warning(
            "GURUPICK_AUTH_TOKEN이 비어 있습니다 — 원격 서버가 인증 없이 열립니다. "
            "공인 IP에 노출하기 전에 토큰을 설정하세요."
        )
    logger.info(
        "gurupick-mcp %s %s 서버 시작: http://%s:%s%s (healthz=%s)",
        __version__, cfg["transport"], cfg["host"], cfg["port"], cfg["endpoint"], cfg["healthz_path"],
    )
    remote.serve_http(app, cfg["host"], cfg["port"])


if __name__ == "__main__":
    main()
