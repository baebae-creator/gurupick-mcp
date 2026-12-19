"""설정·환경변수(.env) 로더.

우선순위: 프로세스 환경변수 > .env 파일 값
.env 탐색 순서: GURUPICK_ENV_FILE → 현재 폴더 .env → 프로젝트 루트 .env

주요 환경변수(전체 목록은 .env.example 참고):
  GURUPICK_DATA_SOURCE   auto(기본) | live | bundled | local
                         · auto   : 로컬 데이터 폴더 → 신선한 캐시 → GitHub raw → 오래된 캐시 → 내장 스냅샷
                         · live   : 항상 GitHub raw 다운로드를 먼저 시도(실패 시 캐시·내장 스냅샷으로 폴백)
                         · bundled: 내장 스냅샷만 사용(네트워크 없음)
                         · local  : GURUPICK_DATA_DIR 폴더의 JSON만 사용
  GURUPICK_DATA_DIR      Guru 저장소의 app/src/data 폴더 같은 로컬 데이터 폴더(선택, auto에서 최우선)
  GURUPICK_CACHE_DIR     다운로드한 JSON 캐시 폴더(기본 ~/.cache/gurupick-mcp)
  GURUPICK_CACHE_TTL     캐시 신선도(초, 기본 21600 = 6시간, 0이면 항상 다시 받음)
  GURUPICK_OFFLINE       1이면 네트워크를 쓰지 않는다(캐시·내장 스냅샷만)
  GURUPICK_RAW_BASE_URL  live 데이터 원본(GitHub raw) 기본 주소
  GURUPICK_HTTP_TIMEOUT  live 다운로드 타임아웃(초, 기본 10)
  GURUPICK_USER_AGENT    live 다운로드 User-Agent
  GURUPICK_TRANSPORT     stdio(기본) | sse | streamable-http
  GURUPICK_HOST / GURUPICK_PORT (기본 127.0.0.1 / 8000)
  GURUPICK_AUTH_TOKEN    원격 HTTP 모드 Bearer 인증 토큰(비우면 인증 없음 — 공인 IP 노출 전 설정)
  GURUPICK_ALLOWED_HOSTS 쉼표 구분 Host 허용 목록(DNS 리바인딩 보호, 선택)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import __version__

APP_NAME = "gurupick-mcp"

PACKAGE_DIR = Path(__file__).resolve().parent
SAMPLE_DIR = PACKAGE_DIR / "sample_data"
# src/gurupick_mcp/config.py → 프로젝트 루트 (src 다음 위)
_PROJECT_ROOT_GUESS = PACKAGE_DIR.parent.parent

DATA_FILES = ("gurus_13f.json", "form4_gurus.json", "macro.json", "koSymbols.json")
DATA_SOURCES = ("auto", "live", "bundled", "local")
DEFAULT_RAW_BASE_URL = "https://raw.githubusercontent.com/baebae-creator/Guru/main/app/src/data"
DEFAULT_CACHE_TTL = 6 * 3600
DEFAULT_HTTP_TIMEOUT = 10
DEFAULT_USER_AGENT = (
    f"gurupick-mcp/{__version__} (GuruPick research MCP; https://github.com/baebae-creator/Guru)"
)

_TRUE = {"1", "true", "yes", "on", "y"}


def _strip_quotes(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def parse_env_file(path: Path) -> dict[str, str]:
    """간단한 KEY=VALUE .env 파서(주석·빈 줄·따옴표 처리)."""
    out: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[len("export "):].strip()
        if "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if not key:
            continue
        # 인라인 주석: 따옴표 밖의 " #" 뒤는 주석으로 본다
        value = _strip_quotes(value.split(" #", 1)[0] if " #" in value and value.strip()[:1] not in ("'", '"') else value)
        out[key] = value
    return out


def env_file_candidates(env: dict[str, str] | None = None) -> list[Path]:
    env = os.environ if env is None else env
    candidates: list[Path] = []
    explicit = (env.get("GURUPICK_ENV_FILE") or "").strip()
    if explicit:
        candidates.append(Path(explicit).expanduser())
    candidates.append(Path.cwd() / ".env")
    candidates.append(_PROJECT_ROOT_GUESS / ".env")
    seen: list[Path] = []
    for c in candidates:
        if c not in seen:
            seen.append(c)
    return seen


def load_env() -> dict[str, str]:
    """`.env` 파일 → 프로세스 환경변수 순으로 합친 dict. 프로세스 환경변수가 항상 우선."""
    merged: dict[str, str] = {}
    for candidate in env_file_candidates():
        if candidate.is_file():
            merged.update(parse_env_file(candidate))
            break  # 가장 먼저 찾은 .env 하나만 사용
    merged.update({k: v for k, v in os.environ.items()})
    return merged


def _flag(env: dict[str, str], key: str, default: bool = False) -> bool:
    raw = (env.get(key) or "").strip().lower()
    if not raw:
        return default
    return raw in _TRUE


def _int(env: dict[str, str], key: str, default: int) -> int:
    raw = (env.get(key) or "").strip()
    if not raw:
        return default
    try:
        return int(float(raw))
    except ValueError:
        return default


@dataclass
class Settings:
    env_file: str | None = None
    data_source: str = "auto"
    data_dir: Path | None = None
    cache_dir: Path = field(default_factory=lambda: Path.home() / ".cache" / "gurupick-mcp")
    cache_ttl: int = DEFAULT_CACHE_TTL
    offline: bool = False
    raw_base_url: str = DEFAULT_RAW_BASE_URL
    http_timeout: int = DEFAULT_HTTP_TIMEOUT
    user_agent: str = DEFAULT_USER_AGENT
    sample_dir: Path = SAMPLE_DIR
    extra: dict[str, Any] = field(default_factory=dict)

    def public_view(self) -> dict[str, Any]:
        return {
            "data_source": self.data_source,
            "data_dir": str(self.data_dir) if self.data_dir else None,
            "cache_dir": str(self.cache_dir),
            "cache_ttl": self.cache_ttl,
            "offline": self.offline,
            "raw_base_url": self.raw_base_url,
            "http_timeout": self.http_timeout,
            "sample_dir": str(self.sample_dir),
        }


def get_settings(env: dict[str, str] | None = None) -> Settings:
    env = load_env() if env is None else env
    env_file: str | None = None
    for candidate in env_file_candidates():
        if candidate.is_file():
            env_file = str(candidate)
            break

    source = (env.get("GURUPICK_DATA_SOURCE") or "auto").strip().lower() or "auto"
    if source not in DATA_SOURCES:
        source = "auto"

    data_dir_raw = (env.get("GURUPICK_DATA_DIR") or "").strip()
    data_dir = Path(data_dir_raw).expanduser() if data_dir_raw else None

    cache_raw = (env.get("GURUPICK_CACHE_DIR") or "").strip()
    if cache_raw:
        cache_dir = Path(cache_raw).expanduser()
    else:
        xdg = (env.get("XDG_CACHE_HOME") or "").strip()
        base = Path(xdg).expanduser() if xdg else (Path.home() / ".cache")
        cache_dir = base / "gurupick-mcp"

    raw_base = (env.get("GURUPICK_RAW_BASE_URL") or DEFAULT_RAW_BASE_URL).strip().rstrip("/") or DEFAULT_RAW_BASE_URL
    timeout = max(1, _int(env, "GURUPICK_HTTP_TIMEOUT", DEFAULT_HTTP_TIMEOUT))
    ua = (env.get("GURUPICK_USER_AGENT") or DEFAULT_USER_AGENT).strip() or DEFAULT_USER_AGENT

    return Settings(
        env_file=env_file,
        data_source=source,
        data_dir=data_dir,
        cache_dir=cache_dir,
        cache_ttl=max(0, _int(env, "GURUPICK_CACHE_TTL", DEFAULT_CACHE_TTL)),
        offline=_flag(env, "GURUPICK_OFFLINE", False),
        raw_base_url=raw_base,
        http_timeout=timeout,
        user_agent=ua,
        sample_dir=SAMPLE_DIR,
    )
