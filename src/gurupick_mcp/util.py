"""공용 유틸 — 시간(KST), JSON 직렬화, 금액 표기."""

from __future__ import annotations

import json
from datetime import date, datetime, timedelta, timezone
from typing import Any

KST = timezone(timedelta(hours=9))


def now_kst() -> datetime:
    return datetime.now(KST)


def now_iso() -> str:
    """ISO 8601 KST 문자열 (초 단위). 예: 2026-12-19T18:45:00+09:00"""
    return now_kst().isoformat(timespec="seconds")


def today_kst() -> date:
    return now_kst().date()


def to_json(data: Any) -> str:
    """MCP 도구 응답용 JSON 문자열(한글 그대로, 기본값은 str 변환)."""
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def parse_date(value: Any) -> date | None:
    """'2026-12-17' · '2026-12-17T22:08:15+00:00' → date (실패 시 None)."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def money_label(value: Any) -> str | None:
    """달러 금액을 짧은 라벨로. 1234567890 → '$1.23B'."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    sign = "-" if v < 0 else ""
    v = abs(v)
    if v >= 1e12:
        return f"{sign}${v / 1e12:.2f}T"
    if v >= 1e9:
        return f"{sign}${v / 1e9:.1f}B"
    if v >= 1e6:
        return f"{sign}${v / 1e6:.1f}M"
    if v >= 1e3:
        return f"{sign}${v / 1e3:.1f}K"
    return f"{sign}${v:,.0f}"


def pct(value: Any, digits: int = 1) -> float | None:
    """소수 비율(0.0221) → 퍼센트(2.21). None은 그대로."""
    try:
        return round(float(value) * 100.0, digits)
    except (TypeError, ValueError):
        return None


def num(value: Any, digits: int | None = None) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return round(f, digits) if digits is not None else f
