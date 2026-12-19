"""구루픽 데이터 로더 — Guru 저장소의 SEC 13F·Form 4·13D·매크로 JSON을 안전하게 적재.

데이터 파일(4종, Guru 저장소 `app/src/data/` 와 같은 형식):
  · gurus_13f.json   — 13F 구루 보유종목·비중·이동·예상 평단가, consensus/overlap/stocks, FRESH 13D
  · form4_gurus.json — Form 4 내부자(창업자·CEO·이사) 지분·거래 내역
  · macro.json       — 연방기금 목표금리·CPI·2년물 금리·FOMC 일정
  · koSymbols.json   — 종목 티커 ↔ 한글·영문 이름·섹터

로딩 우선순위(GURUPICK_DATA_SOURCE=auto 기본):
  1. GURUPICK_DATA_DIR 가 지정돼 있으면 그 로컬 폴더
  2. GURUPICK_CACHE_DIR 의 신선한 캐시(CACHE_TTL 이내, 기본 6시간)
  3. GitHub raw 에서 live 다운로드(성공하면 캐시에 원자적 저장)
  4. 오래된 캐시(cache-stale)
  5. 패키지에 내장된 스냅샷(sample_data/) — 오프라인·테스트에서도 100% 동작

어떤 단계가 실패해도 다음 단계로 폴백하며, 경고는 bundle.warnings 에 남습니다.
"""

from __future__ import annotations

import json
import os
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import config
from .util import now_iso

MAX_FETCH_BYTES = 64 * 1024 * 1024  # 64MB 안전 상한
_MEMO_TTL_MAX = 300.0
_MEMO: dict[str, Any] = {"key": None, "bundle": None, "at": 0.0}


def clear_memory_cache() -> None:
    """프로세스 메모리 캐시 비우기(테스트·refresh용)."""
    _MEMO.update({"key": None, "bundle": None, "at": 0.0})


# ---------------------------------------------------------------------------
# DataBundle — 적재된 스냅샷과 조회 인덱스
# ---------------------------------------------------------------------------


@dataclass
class DataBundle:
    gurus13f: dict[str, Any]
    form4: dict[str, Any]
    macro: dict[str, Any]
    ko_symbols: list[Any]
    origins: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    loaded_at: str = field(default_factory=now_iso)
    source_label: str = "bundled"
    _idx: dict[str, Any] = field(default_factory=dict, repr=False, compare=False)

    # -- 기본 컬렉션 ---------------------------------------------------------
    @property
    def gurus13(self) -> list[dict[str, Any]]:
        return [g for g in (self.gurus13f.get("gurus") or []) if isinstance(g, dict)]

    @property
    def form4_gurus(self) -> list[dict[str, Any]]:
        return [g for g in (self.form4.get("gurus") or []) if isinstance(g, dict)]

    @property
    def stocks(self) -> list[dict[str, Any]]:
        return [s for s in (self.gurus13f.get("stocks") or []) if isinstance(s, dict)]

    @property
    def overlap(self) -> list[dict[str, Any]]:
        return [o for o in (self.gurus13f.get("overlap") or []) if isinstance(o, dict)]

    @property
    def consensus(self) -> list[dict[str, Any]]:
        return [c for c in (self.gurus13f.get("consensus") or []) if isinstance(c, dict)]

    @property
    def fresh13d(self) -> list[dict[str, Any]]:
        return [f for f in (self.gurus13f.get("fresh13d") or []) if isinstance(f, dict)]

    # -- 인덱스 --------------------------------------------------------------
    def _get_idx(self, name: str, builder) -> Any:
        if name not in self._idx:
            self._idx[name] = builder()
        return self._idx[name]

    @property
    def guru13_by_id(self) -> dict[str, dict[str, Any]]:
        return self._get_idx("guru13", lambda: {str(g.get("id")): g for g in self.gurus13 if g.get("id")})

    @property
    def form4_by_id(self) -> dict[str, dict[str, Any]]:
        return self._get_idx("form4", lambda: {str(g.get("id")): g for g in self.form4_gurus if g.get("id")})

    @property
    def stocks_by_ticker(self) -> dict[str, dict[str, Any]]:
        def build() -> dict[str, dict[str, Any]]:
            out: dict[str, dict[str, Any]] = {}
            for s in self.stocks:
                ticker = str(s.get("ticker") or "").strip().upper()
                if not ticker:
                    continue
                prev = out.get(ticker)
                # 같은 티커가 여러 클래스(CUSIP)로 있으면 보유 구루 수가 많은 쪽을 대표로
                if prev is None or int(s.get("holderCount") or 0) > int(prev.get("holderCount") or 0):
                    out[ticker] = s
            return out

        return self._get_idx("stocks_by_ticker", build)

    @property
    def stocks_by_cusip(self) -> dict[str, dict[str, Any]]:
        return self._get_idx(
            "stocks_by_cusip",
            lambda: {str(s.get("cusip")): s for s in self.stocks if s.get("cusip")},
        )

    @property
    def overlap_by_ticker(self) -> dict[str, dict[str, Any]]:
        return self._get_idx(
            "overlap_by_ticker",
            lambda: {
                str(o.get("ticker")).upper(): o
                for o in self.overlap
                if str(o.get("ticker") or "").strip()
            },
        )

    @property
    def consensus_by_ticker(self) -> dict[str, dict[str, Any]]:
        return self._get_idx(
            "consensus_by_ticker",
            lambda: {
                str(c.get("ticker")).upper(): c
                for c in self.consensus
                if str(c.get("ticker") or "").strip()
            },
        )

    @property
    def ko_by_ticker(self) -> dict[str, dict[str, Any]]:
        return self._get_idx(
            "ko_by_ticker",
            lambda: {
                str(k.get("s")).upper(): k
                for k in self.ko_symbols
                if isinstance(k, dict) and k.get("s")
            },
        )


# ---------------------------------------------------------------------------
# 파일 읽기·다운로드
# ---------------------------------------------------------------------------


def _read_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as fh:
        return json.load(fh)


def _try_read_local_dir(directory: Path | None, required: tuple[str, ...]) -> tuple[dict[str, Any] | None, list[str]]:
    """폴더에서 required 파일을 모두 읽는다. 하나라도 없거나 깨지면 (None, 사유)."""
    if directory is None:
        return None, ["GURUPICK_DATA_DIR 이 지정되지 않았습니다"]
    directory = Path(directory)
    if not directory.is_dir():
        return None, [f"데이터 폴더가 없습니다: {directory}"]
    out: dict[str, Any] = {}
    problems: list[str] = []
    for name in required:
        p = directory / name
        if not p.is_file():
            problems.append(f"{name} 없음")
            continue
        try:
            out[name] = _read_json(p)
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{name} 파싱 실패({type(exc).__name__})")
    if problems:
        return None, problems
    return out, []


def _fetch_bytes(url: str, timeout: int, user_agent: str) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": user_agent,
            "Accept": "application/json,*/*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as res:  # noqa: S310 - 설정으로 지정한 https 원본만
        data = res.read(MAX_FETCH_BYTES + 1)
    if len(data) > MAX_FETCH_BYTES:
        raise ValueError(f"응답이 너무 큽니다({len(data)} bytes > {MAX_FETCH_BYTES})")
    return data


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _fetch_and_cache(name: str, settings: config.Settings, warnings: list[str]) -> Any | None:
    """GitHub raw에서 JSON 하나를 받아 검증 후 캐시에 저장. 실패하면 None + 경고."""
    url = f"{settings.raw_base_url}/{name}"
    try:
        raw = _fetch_bytes(url, settings.http_timeout, settings.user_agent)
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"live 다운로드 실패 {name}: {type(exc).__name__}: {str(exc)[:160]}")
        return None
    try:
        _atomic_write(Path(settings.cache_dir) / name, raw)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"캐시 저장 실패 {name}: {type(exc).__name__}")
    return data


def load_snapshot(
    settings: config.Settings | None = None,
    refresh: bool = False,
    *,
    network: bool | None = None,
) -> DataBundle:
    """데이터 스냅샷을 적재한다. 실패해도 내장 스냅샷으로 항상 반환한다.

    network=False 를 주면 즉시 오프라인으로 본다(테스트용).
    """
    settings = settings or config.get_settings()
    allow_network = (not settings.offline) if network is None else (bool(network) and not settings.offline)

    key = (
        settings.data_source,
        str(settings.data_dir) if settings.data_dir else None,
        str(settings.cache_dir),
        settings.cache_ttl,
        allow_network,
        settings.raw_base_url,
        str(settings.sample_dir),
    )
    now_mono = time.monotonic()
    memo_ttl = min(float(settings.cache_ttl), _MEMO_TTL_MAX) if settings.cache_ttl > 0 else 0.0
    if (
        not refresh
        and memo_ttl > 0
        and _MEMO["bundle"] is not None
        and _MEMO["key"] == key
        and (now_mono - float(_MEMO["at"])) < memo_ttl
    ):
        return _MEMO["bundle"]

    sample_dir = Path(settings.sample_dir)
    cache_dir = Path(settings.cache_dir)
    origins: dict[str, str] = {}
    resolved: dict[str, Any] = {}
    warnings: list[str] = []

    def bundled_fallback(only_missing: bool = True) -> None:
        for name in config.DATA_FILES:
            if only_missing and name in resolved:
                continue
            try:
                resolved[name] = _read_json(sample_dir / name)
                origins[name] = "bundled"
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"내장 스냅샷 읽기 실패 {name}: {type(exc).__name__}")
                resolved[name] = {} if name not in ("koSymbols.json",) else []
                origins[name] = "bundled"

    def finish(bundle: DataBundle) -> DataBundle:
        if memo_ttl > 0:
            _MEMO.update({"key": key, "bundle": bundle, "at": time.monotonic()})
        return bundle

    # 1) bundled 전용
    if settings.data_source == "bundled":
        bundled_fallback(only_missing=False)
        return finish(_make_bundle(resolved, origins, warnings))

    # 2) 로컬 데이터 폴더 (local 전용이거나 auto + GURUPICK_DATA_DIR 지정)
    if settings.data_source == "local" or (settings.data_source == "auto" and settings.data_dir is not None):
        local, problems = _try_read_local_dir(settings.data_dir, config.DATA_FILES)
        if local is not None:
            for name in config.DATA_FILES:
                resolved[name] = local[name]
                origins[name] = "local"
            return finish(_make_bundle(resolved, origins, warnings))
        warnings.append("로컬 데이터 폴더를 읽지 못해 캐시·내장 스냅샷으로 폴백: " + "; ".join(problems))
        if settings.data_source == "local":
            bundled_fallback(only_missing=False)
            return finish(_make_bundle(resolved, origins, warnings))

    # 3) 캐시·live
    want_network = allow_network and settings.data_source in ("auto", "live")
    if not allow_network and settings.data_source == "live":
        warnings.append("오프라인 모드라 live 다운로드를 건너뜁니다(캐시·내장 스냅샷 사용).")

    for name in config.DATA_FILES:
        cache_path = cache_dir / name
        cache_exists = cache_path.is_file()
        fresh = False
        if cache_exists and not refresh and settings.cache_ttl > 0:
            try:
                age = time.time() - cache_path.stat().st_mtime
                fresh = age <= settings.cache_ttl
            except OSError:
                fresh = False

        # auto: 신선한 캐시는 그대로 사용(live모드·refresh·TTL 0은 건너뜀)
        if settings.data_source == "auto" and fresh and not refresh:
            try:
                resolved[name] = _read_json(cache_path)
                origins[name] = "cache"
                continue
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"캐시 읽기 실패 {name}: {type(exc).__name__}")

        # 네트워크 시도
        if want_network:
            data = _fetch_and_cache(name, settings, warnings)
            if data is not None:
                resolved[name] = data
                origins[name] = "live"
                continue

        # 오래된 캐시라도 있으면 사용
        if cache_exists:
            try:
                resolved[name] = _read_json(cache_path)
                origins[name] = "cache-stale"
                continue
            except Exception as exc:  # noqa: BLE001
                warnings.append(f"캐시 읽기 실패 {name}: {type(exc).__name__}")

    bundled_fallback(only_missing=True)
    return finish(_make_bundle(resolved, origins, warnings))


def _make_bundle(resolved: dict[str, Any], origins: dict[str, str], warnings: list[str]) -> DataBundle:
    origins_sorted = {name: origins.get(name, "bundled") for name in config.DATA_FILES}
    labels = sorted(set(origins_sorted.values()))
    source_label = labels[0] if len(labels) == 1 else "+".join(labels)
    return DataBundle(
        gurus13f=resolved.get("gurus_13f.json") or {},
        form4=resolved.get("form4_gurus.json") or {},
        macro=resolved.get("macro.json") or {},
        ko_symbols=resolved.get("koSymbols.json") or [],
        origins=origins_sorted,
        warnings=list(warnings),
        source_label=source_label,
    )


def refresh_snapshot(settings: config.Settings | None = None) -> DataBundle:
    """강제 재적재 — auto/live 면 네트워크부터 다시 시도한다."""
    clear_memory_cache()
    settings = settings or config.get_settings()
    return load_snapshot(settings, refresh=True)


# ---------------------------------------------------------------------------
# 상태 요약
# ---------------------------------------------------------------------------


def bundle_status(bundle: DataBundle, settings: config.Settings | None = None) -> dict[str, Any]:
    g13 = bundle.gurus13f or {}
    f4 = bundle.form4 or {}
    macro = bundle.macro or {}
    gurus = bundle.gurus13
    form4_gurus = bundle.form4_gurus
    insider_tx = 0
    for g in form4_gurus:
        info = g.get("form4") or {}
        insider_tx += len(info.get("transactions") or [])
    payload: dict[str, Any] = {
        "ok": True,
        "server": config.APP_NAME,
        "data": {
            "source": bundle.source_label,
            "origins": bundle.origins,
            "loadedAt": bundle.loaded_at,
            "warnings": bundle.warnings[:20],
            "generatedAt": {
                "gurus13f": g13.get("generatedAt"),
                "form4": f4.get("generatedAt"),
                "macro": macro.get("updatedAt"),
            },
            "latestReportDate": g13.get("latestReportDate"),
            "quarterDates": g13.get("quarterDates") or [],
            "counts": {
                "gurus13f": len(gurus),
                "gurusWithHoldings": sum(1 for g in gurus if g.get("holdings")),
                "form4Gurus": len(form4_gurus),
                "insiderTransactions": insider_tx,
                "stocks": len(bundle.stocks),
                "overlap": len(bundle.overlap),
                "consensus": len(bundle.consensus),
                "fresh13d": len(bundle.fresh13d),
                "fresh13dActivist": sum(1 for f in bundle.fresh13d if f.get("stance") == "activist"),
                "koSymbols": len(bundle.ko_symbols),
            },
        },
    }
    if settings is not None:
        payload["settings"] = settings.public_view()
    return payload
