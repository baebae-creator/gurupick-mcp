"""구루픽 리서치 로직 — 13F 포트폴리오·이동·겹침·예상 평단가, Form 4 내부자, FRESH 13D, 매크로, 컨빅션 스크리닝.

모든 함수는 순수 계산(네트워크 없음)이며 DataBundle(스냅샷)을 입력으로 받는다.
반환은 dict(서버에서 JSON 문자열로 직렬화).
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any, Iterable

from .datasource import DataBundle
from .util import money_label, num, parse_date, pct, today_kst

# ---------------------------------------------------------------------------
# 공통 정규화·포맷
# ---------------------------------------------------------------------------

_CHANGE_ALIASES = {
    "new": "new",
    "신규": "new",
    "신규매수": "new",
    "신규 매수": "new",
    "매수": "new",
    "increase": "increase",
    "확대": "increase",
    "비중확대": "increase",
    "비중 확대": "increase",
    "add": "increase",
    "decrease": "decrease",
    "축소": "decrease",
    "비중축소": "decrease",
    "비중 축소": "decrease",
    "trim": "decrease",
    "unchanged": "unchanged",
    "유지": "unchanged",
    "hold": "unchanged",
    "sold_out": "sold_out",
    "soldout": "sold_out",
    "sold-out": "sold_out",
    "전량매도": "sold_out",
    "전량 매도": "sold_out",
    "매도": "sold_out",
    "exit": "sold_out",
}

_MOVE_TYPE_ALIASES = {
    "all": "all",
    "전체": "all",
    "new": "new",
    "신규": "new",
    "신규매수": "new",
    "신규 매수": "new",
    "increase": "increase",
    "확대": "increase",
    "비중확대": "increase",
    "비중 확대": "increase",
    "decrease": "decrease",
    "축소": "decrease",
    "비중축소": "decrease",
    "비중 축소": "decrease",
    "sold_out": "sold_out",
    "soldout": "sold_out",
    "sold-out": "sold_out",
    "전량매도": "sold_out",
    "전량 매도": "sold_out",
    "매도": "sold_out",
    "buy": "buy",
    "매수": "buy",
}

_SIDE_ALIASES = {
    "all": "all",
    "전체": "all",
    "buy": "buy",
    "매수": "buy",
    "장내매수": "buy",
    "sell": "sell",
    "매도": "sell",
    "장내매도": "sell",
    "award": "award",
    "보상": "award",
    "지급": "award",
    "tax": "tax",
    "세금": "tax",
    "원천징수": "tax",
    "gift": "gift",
    "증여": "gift",
    "option": "option",
    "옵션": "option",
    "행사": "option",
    "disposal": "disposal",
    "처분": "disposal",
    "other": "other",
}

_STANCE_ALIASES = {
    "activist": "activist",
    "행동주의": "activist",
    "13d": "activist",
    "sc 13d": "activist",
    "passive": "passive",
    "패시브": "passive",
    "13g": "passive",
    "sc 13g": "passive",
    "all": "all",
    "전체": "all",
}

# Form 4 거래 코드 → 카테고리
_CODE_CATEGORY = {
    "P": "buy",      # 장내 매수(open market purchase)
    "S": "sell",     # 장내 매도(open market sale)
    "A": "award",    # 보상 지급(grant/award)
    "F": "tax",      # 세금 원천징수(tax withholding)
    "G": "gift",     # 증여(gift)
    "M": "option",   # 옵션 행사(exercise)
    "C": "option",   # 전환(conversion)
    "D": "disposal",  # 처분(disposition)
    "J": "other",
}

_CATEGORY_LABEL_KO = {
    "buy": "장내 매수",
    "sell": "장내 매도",
    "award": "보상 지급",
    "tax": "세금 원천징수",
    "gift": "증여",
    "option": "옵션 행사·전환",
    "disposal": "처분",
    "other": "기타",
}

_SIDE_CATEGORIES: dict[str, set[str] | None] = {
    "all": None,
    "buy": {"buy"},
    "sell": {"sell"},
    "award": {"award"},
    "tax": {"tax"},
    "gift": {"gift"},
    "option": {"option"},
    "disposal": {"disposal", "tax", "gift", "other"},
    "other": {"other", "disposal"},
}


def normalize_ticker(value: Any) -> str:
    """'$nvda ' · 'BRK.B' → 'NVDA' · 'BRK-B'."""
    text = str(value or "").strip().upper().replace("$", "")
    text = text.replace(".", "-")
    return text


def _clamp_limit(limit: Any, default: int = 20, upper: int = 200) -> int:
    try:
        n = int(limit)
    except (TypeError, ValueError):
        n = default
    if n <= 0:
        n = default
    return max(1, min(n, upper))


def _compact(obj: Any) -> dict[str, Any]:
    """None 값을 빼되 False/0은 남기는 요약 dict."""
    return {k: v for k, v in obj.items() if v is not None}


def _guru_min(g: dict[str, Any]) -> dict[str, Any]:
    return {
        "guruId": g.get("id"),
        "nameKo": g.get("nameKo"),
        "fundShort": g.get("fundShort"),
    }


# ---------------------------------------------------------------------------
# 구루 찾기·요약
# ---------------------------------------------------------------------------


def find_guru(bundle: DataBundle, query: Any) -> dict[str, Any] | None:
    """id·한글/영문 이름·펀드명(부분 일치 포함)으로 구루 하나를 찾는다."""
    raw = str(query or "").strip()
    if not raw:
        return None
    q = raw.lower()
    q_nospace = q.replace(" ", "")

    for kind, index in (("13f", bundle.guru13_by_id), ("form4", bundle.form4_by_id)):
        if raw in index:
            return {"kind": kind, "guru": index[raw], "matchedBy": "id", "matches": [raw]}

    # id 대소문자 무시
    for kind, index in (("13f", bundle.guru13_by_id), ("form4", bundle.form4_by_id)):
        for gid, g in index.items():
            if gid.lower() == q:
                return {"kind": kind, "guru": g, "matchedBy": "id", "matches": [gid]}

    def candidates() -> list[tuple[str, dict[str, Any], str]]:
        out: list[tuple[str, dict[str, Any], str]] = []
        for kind, gurus in (("13f", bundle.gurus13), ("form4", bundle.form4_gurus)):
            for g in gurus:
                fields = [
                    str(g.get("id") or "").lower(),
                    str(g.get("nameKo") or "").lower(),
                    str(g.get("nameEn") or "").lower(),
                    str(g.get("fund") or "").lower(),
                    str(g.get("fundShort") or "").lower(),
                ]
                if kind == "form4":
                    fields.append(str(g.get("fundShort") or "").lower())
                exact = q in fields or q_nospace in [f.replace(" ", "") for f in fields]
                partial = any(q in f for f in fields if f) or any(
                    q_nospace in f.replace(" ", "") for f in fields if f
                )
                if exact:
                    out.append((kind, g, "exact"))
                elif partial:
                    out.append((kind, g, "partial"))
        return out

    found = candidates()
    if not found:
        return None
    # exact 우선, 그다음 13F(데이터 있는 쪽) 우선
    found.sort(key=lambda x: (0 if x[2] == "exact" else 1, 0 if x[0] == "13f" else 1, int(x[1].get("rank") or 999)))
    kind, g, matched_by = found[0]
    matches = [str(x[1].get("id")) for x in found if x[1].get("id") != g.get("id")][:8]
    return {"kind": kind, "guru": g, "matchedBy": matched_by, "matches": matches}


def _guru_profile(g: dict[str, Any], kind: str) -> dict[str, Any]:
    if kind == "form4":
        info = g.get("form4") or {}
        return {
            "id": g.get("id"),
            "kind": "form4",
            "nameKo": g.get("nameKo"),
            "nameEn": g.get("nameEn"),
            "fund": g.get("fund"),
            "fundShort": g.get("fundShort"),
            "cik": g.get("cik"),
            "reportDate": g.get("reportDate"),
            "filingDate": g.get("filingDate"),
            "formType": g.get("formType") or "4",
            "note": g.get("note"),
            "form4Ticker": info.get("ticker"),
            "relationship": info.get("relationship"),
        }
    return {
        "id": g.get("id"),
        "kind": "13f",
        "nameKo": g.get("nameKo"),
        "nameEn": g.get("nameEn"),
        "fund": g.get("fund"),
        "fundShort": g.get("fundShort"),
        "cik": g.get("cik"),
        "cagr": g.get("cagr"),
        "cagrPeriod": g.get("cagrPeriod"),
        "cagrBasis": g.get("cagrBasis"),
        "note": g.get("note"),
        "reportDate": g.get("reportDate"),
        "filingDate": g.get("filingDate"),
        "formType": g.get("formType"),
        "accession": g.get("accession"),
        "totalValue": g.get("totalValue"),
        "totalValueLabel": g.get("totalValueLabel") or money_label(g.get("totalValue")),
        "positionCount": g.get("positionCount"),
        "holdingsShown": g.get("holdingsShown") or len(g.get("holdings") or []),
        "holdingsTotal": g.get("holdingsTotal") or g.get("positionCount"),
        "prevReportDate": g.get("prevReportDate"),
        "return13f": g.get("return13f"),
        "no13f": bool(g.get("no13f")),
        "dataNote": g.get("dataNote"),
        "quarterDates": g.get("quarters") or [],
        "history": g.get("history") or [],
        "rank": g.get("rank"),
    }


def list_gurus(
    bundle: DataBundle,
    query: str | None = None,
    sort: str = "rank",
    limit: int = 30,
    kind: str = "all",
) -> dict[str, Any]:
    """구루 목록(13F 펀드 + Form 4 내부자) — 순위·수익률·운용자산·이름으로 정렬·검색."""
    kind_norm = str(kind or "all").strip().lower()
    if kind_norm in ("13f", "fund", "펀드"):
        kind_norm = "13f"
    elif kind_norm in ("form4", "insider", "내부자"):
        kind_norm = "form4"
    else:
        kind_norm = "all"

    rows: list[dict[str, Any]] = []
    q = str(query or "").strip().lower()

    if kind_norm in ("all", "13f"):
        for g in bundle.gurus13:
            profile = _guru_profile(g, "13f")
            top = None
            holdings = g.get("holdings") or []
            if holdings:
                h0 = holdings[0]
                top = _compact(
                    {
                        "ticker": h0.get("ticker"),
                        "issuer": h0.get("issuer"),
                        "weightPct": pct(h0.get("weight"), 2),
                    }
                )
            profile["topHolding"] = top
            profile["searchText"] = " ".join(
                str(x or "") for x in (g.get("id"), g.get("nameKo"), g.get("nameEn"), g.get("fund"), g.get("fundShort"))
            ).lower()
            rows.append(profile)

    if kind_norm in ("all", "form4"):
        for g in bundle.form4_gurus:
            info = g.get("form4") or {}
            profile = _guru_profile(g, "form4")
            profile.update(
                {
                    "form4Ticker": info.get("ticker"),
                    "relationship": info.get("relationship"),
                    "sharesOwned": info.get("sharesOwned"),
                    "ownershipPct": info.get("ownershipPct"),
                    "marketValue": info.get("marketValue"),
                    "marketValueLabel": info.get("marketValueLabel") or money_label(info.get("marketValue")),
                    "latestTransactionDate": info.get("latestDate"),
                    "transactionCount": len(info.get("transactions") or []),
                }
            )
            profile["searchText"] = " ".join(
                str(x or "")
                for x in (
                    g.get("id"), g.get("nameKo"), g.get("nameEn"), g.get("fund"), g.get("fundShort"), info.get("ticker"), info.get("relationship"),
                )
            ).lower()
            rows.append(profile)

    if q:
        rows = [r for r in rows if q in r.get("searchText", "")]
    for r in rows:
        r.pop("searchText", None)


    sort_norm = str(sort or "rank").strip().lower()
    if sort_norm in ("cagr", "return", "수익률"):
        rows.sort(key=lambda r: (r.get("cagr") is None, -(r.get("cagr") or 0.0), r.get("rank") or 999))
    elif sort_norm in ("totalvalue", "aum", "자산", "total_value"):
        rows.sort(key=lambda r: (-(r.get("totalValue") or r.get("marketValue") or 0.0), r.get("rank") or 999))
    elif sort_norm in ("return13f", "returnoneyear", "oneyear", "13f수익률"):
        def _ret(r: dict[str, Any]) -> float:
            return float(((r.get("return13f") or {}).get("oneYear")) or -1e9)

        rows.sort(key=lambda r: -_ret(r))
    elif sort_norm in ("name", "이름"):
        rows.sort(key=lambda r: str(r.get("nameKo") or r.get("nameEn") or ""))
    elif sort_norm in ("positions", "종목수"):
        rows.sort(key=lambda r: -(r.get("positionCount") or 0))
    else:  # rank — 13F 순위, 그다음 Form 4 인물(시가총액 순)
        rows.sort(
            key=lambda r: (
                0 if r.get("kind") == "13f" else 1,
                r.get("rank") or 999 if r.get("kind") == "13f" else 0,
                -(r.get("marketValue") or 0) if r.get("kind") == "form4" else 0,
                str(r.get("nameKo") or ""),
            )
        )

    total = len(rows)
    n = _clamp_limit(limit, default=30, upper=200)
    return {
        "ok": True,
        "query": query or None,
        "kind": kind_norm,
        "sort": sort_norm,
        "total": total,
        "count": len(rows[:n]),
        "gurus": rows[:n],
        "dataSource": bundle.source_label,
        "asOf": bundle.gurus13f.get("latestReportDate"),
        "form4AsOf": bundle.form4.get("generatedAt"),
    }


# ---------------------------------------------------------------------------
# get_guru_portfolio
# ---------------------------------------------------------------------------


def _holding_row(h: dict[str, Any]) -> dict[str, Any]:
    return _compact(
        {
            "ticker": h.get("ticker"),
            "issuer": h.get("issuer"),
            "titleOfClass": h.get("titleOfClass"),
            "option": h.get("option"),
            "cusip": h.get("cusip"),
            "weightPct": pct(h.get("weight"), 2),
            "value": h.get("value"),
            "valueLabel": money_label(h.get("value")),
            "shares": h.get("shares"),
            "change": h.get("change"),
            "prevShares": h.get("prevShares"),
            "sharesDeltaPct": pct(h.get("sharesDelta"), 1),
            "estAvg": num(h.get("estAvg"), 2),
            "price": num(h.get("price"), 2),
            "premiumPct": h.get("premiumPct"),
            "trend": h.get("trend"),
        }
    )


def _sold_out_row(bundle: DataBundle, g: dict[str, Any], s: dict[str, Any]) -> dict[str, Any]:
    stock = bundle.stocks_by_cusip.get(str(s.get("cusip") or "")) or {}
    row = _guru_min(g)
    row.update(
        _compact(
            {
                "ticker": s.get("ticker") or stock.get("ticker"),
                "issuer": s.get("issuer"),
                "titleOfClass": s.get("titleOfClass"),
                "cusip": s.get("cusip"),
                "change": "sold_out",
                "prevShares": s.get("prevShares"),
                "prevValue": s.get("prevValue"),
                "valueLabel": money_label(s.get("prevValue")),
                "sharesDeltaPct": -100.0,
            }
        )
    )
    return row


def get_guru_portfolio(
    bundle: DataBundle,
    guru_id: str,
    limit: int = 20,
    sort: str = "weight",
    change: str | None = None,
    ticker: str | None = None,
    include_sold_out: bool = True,
    sold_out_limit: int = 10,
) -> dict[str, Any]:
    """구루의 최신 13F 보유종목·비중·예상 평단가(또는 Form 4 내부자 지분)를 돌려준다."""
    found = find_guru(bundle, guru_id)
    if not found:
        return {
            "ok": False,
            "error": "guru_not_found",
            "message": f"'{guru_id}' 에 해당하는 구루를 찾지 못했습니다. list_gurus 로 id를 확인하세요.",
        }
    g, kind = found["guru"], found["kind"]

    # Form 4 전용 인물
    if kind == "form4":
        info = g.get("form4") or {}
        holdings = []
        for h in g.get("holdings") or []:
            holdings.append(
                _compact(
                    {
                        "ticker": h.get("ticker"),
                        "issuer": h.get("issuer"),
                        "titleOfClass": h.get("titleOfClass"),
                        "shares": h.get("shares"),
                        "value": h.get("value"),
                        "valueLabel": money_label(h.get("value")),
                        "weightPct": pct(h.get("weight"), 2),
                    }
                )
            )
        txs = list(info.get("transactions") or [])
        txs.sort(key=lambda t: str(t.get("date") or ""), reverse=True)
        n = _clamp_limit(limit, default=20, upper=200)
        return {
            "ok": True,
            "kind": "form4",
            "guru": _guru_profile(g, "form4"),
            "holdings": holdings[:n],
            "form4": {
                "issuer": info.get("issuer"),
                "ticker": info.get("ticker"),
                "relationship": info.get("relationship"),
                "sharesOwned": info.get("sharesOwned"),
                "ownershipPct": info.get("ownershipPct"),
                "marketValue": info.get("marketValue"),
                "marketValueLabel": info.get("marketValueLabel") or money_label(info.get("marketValue")),
                "latestDate": info.get("latestDate"),
                "ownershipAsOf": info.get("ownershipAsOf"),
                "transactions": txs[: max(n, 10)],
            },
            "message": "이 인물은 13F 펀드가 없어 Form 4 개인 내부자 공시로만 제공됩니다. 내부자 거래 필터는 get_insider_trades(guru_id=...) 를 쓰세요.",
            "otherMatches": [m for m in (found.get("matches") or []) if m != g.get("id")],
            "dataSource": bundle.source_label,
        }

    # 13F 구루
    profile = _guru_profile(g, "13f")
    holdings_all = [h for h in (g.get("holdings") or []) if isinstance(h, dict)]

    change_norm = None
    if change:
        change_norm = _CHANGE_ALIASES.get(str(change).strip().lower())
        if change_norm is None:
            valid = "new, increase, decrease, unchanged"
            return {"ok": False, "error": "invalid_change", "message": f"change 값이 올바르지 않습니다({change}). 사용 가능: {valid}"}

    ticker_filter = normalize_ticker(ticker) if ticker else None
    ticker_raw = str(ticker or "").strip().lower()

    filtered = holdings_all
    if change_norm:
        filtered = [h for h in filtered if str(h.get("change")) == change_norm]
    if ticker_filter:
        filtered = [
            h
            for h in filtered
            if normalize_ticker(h.get("ticker")) == ticker_filter
            or ticker_raw in str(h.get("issuer") or "").lower()
        ]

    sort_norm = str(sort or "weight").strip().lower()
    if sort_norm in ("value", "금액"):
        filtered.sort(key=lambda h: -(h.get("value") or 0))
    elif sort_norm in ("change", "delta", "sharesdelta"):
        filtered.sort(key=lambda h: -((h.get("sharesDelta") or 0) if h.get("change") != "new" else 1e9))
    elif sort_norm in ("estavg", "평단가"):
        filtered.sort(key=lambda h: -(h.get("estAvg") or 0))
    elif sort_norm in ("premium", "premiumpct"):
        filtered.sort(key=lambda h: -(h.get("premiumPct") if h.get("premiumPct") is not None else -1e9))
    else:  # weight
        sort_norm = "weight"
        # 이미 비중 내림차순이지만 명시적으로 다시 정렬
        order = {id(h): i for i, h in enumerate(holdings_all)}
        filtered = sorted(filtered, key=lambda h: order.get(id(h), 0))

    counts: dict[str, int] = {"new": 0, "increase": 0, "decrease": 0, "unchanged": 0}
    for h in holdings_all:
        c = str(h.get("change"))
        if c in counts:
            counts[c] += 1

    n = _clamp_limit(limit, default=20, upper=200)
    sold_out_all = list(g.get("soldOut") or [])

    result: dict[str, Any] = {
        "ok": True,
        "kind": "13f",
        "guru": profile,
        "counts": counts,
        "soldOutCount": len(sold_out_all),
        "filteredCount": len(filtered),
        "returned": len(filtered[:n]),
        "holdings": [_holding_row(h) for h in filtered[:n]],
        "method": {
            "estAvg": "최근 6분기 13F 보고 가액÷주식수로 추정한 예상 평균 매입단가(분할 보정, 추정치)",
            "premiumPct": "현재가 ÷ 예상 평단가 − 1 (%)",
            "weightPct": "포트폴리오 내 비중(%)",
            "sharesDeltaPct": "직전 분기 대비 주식수 변화율(%)",
        },
        "otherMatches": [m for m in (found.get("matches") or []) if m != g.get("id")],
        "dataSource": bundle.source_label,
        "asOf": g.get("reportDate") or bundle.gurus13f.get("latestReportDate"),
    }
    if include_sold_out:
        sl = _clamp_limit(sold_out_limit, default=10, upper=100)
        result["soldOut"] = [_sold_out_row(bundle, g, s) for s in sold_out_all[:sl]]
    return result


# ---------------------------------------------------------------------------
# get_guru_moves
# ---------------------------------------------------------------------------


def get_guru_moves(
    bundle: DataBundle,
    guru_id: str | None = None,
    move_type: str = "all",
    limit: int = 20,
    sort: str | None = None,
) -> dict[str, Any]:
    """신규 매수(new)·비중 확대(increase)·축소(decrease)·전량 매도(sold_out) 이동을 조회한다.

    guru_id 를 주면 그 구루의 이동만, 비우면 전체 구루 시장 이동 리더보드(금액순)를 돌려준다.
    """
    mt_raw = str(move_type or "all").strip().lower()
    mt = _MOVE_TYPE_ALIASES.get(mt_raw)
    if mt is None:
        return {
            "ok": False,
            "error": "invalid_move_type",
            "message": f"move_type 값이 올바르지 않습니다({move_type}). 사용 가능: all, new, increase, decrease, sold_out, buy",
        }
    n = _clamp_limit(limit, default=20, upper=200)
    sort_norm = str(sort or "").strip().lower() or None

    def _wanted(change: str) -> bool:
        if mt == "all":
            return change in ("new", "increase", "decrease", "sold_out")
        if mt == "buy":
            return change in ("new", "increase")
        return change == mt

    def _sort_rows(rows: list[dict[str, Any]], status: str) -> None:
        key_mode = sort_norm or status
        if key_mode in ("delta", "sharesdelta", "변화율"):
            rows.sort(key=lambda r: -(r.get("sharesDeltaPct") or 0))
        elif key_mode in ("change", "변화"):
            rows.sort(key=lambda r: -(r.get("sharesDeltaPct") or 0))
        else:
            rows.sort(key=lambda r: -(r.get("prevValue") or r.get("value") or 0))

    if guru_id:
        found = find_guru(bundle, guru_id)
        if not found:
            return {
                "ok": False,
                "error": "guru_not_found",
                "message": f"'{guru_id}' 에 해당하는 구루를 찾지 못했습니다. list_gurus 로 id를 확인하세요.",
            }
        g, kind = found["guru"], found["kind"]
        if kind == "form4":
            return {
                "ok": False,
                "error": "not_13f_guru",
                "message": f"'{guru_id}' 는 Form 4 내부자 공시만 있는 인물입니다. get_insider_trades(guru_id='{g.get('id')}') 로 내부자 매수·매도를 조회하세요.",
            }
        holdings = [h for h in (g.get("holdings") or []) if isinstance(h, dict)]
        counts = {"new": 0, "increase": 0, "decrease": 0, "unchanged": 0}
        for h in holdings:
            c = str(h.get("change"))
            if c in counts:
                counts[c] += 1
        sold_out_all = list(g.get("soldOut") or [])
        counts["sold_out"] = len(sold_out_all)

        rows: list[dict[str, Any]] = []
        for h in holdings:
            c = str(h.get("change"))
            if not _wanted(c):
                continue
            row = _holding_row(h)
            row["change"] = c
            rows.append(row)
        if _wanted("sold_out"):
            rows.extend(_sold_out_row(bundle, g, s) for s in sold_out_all)

        if sort_norm:
            _sort_rows(rows, "value")
        elif mt == "sold_out":
            rows.sort(key=lambda r: -(r.get("prevValue") or r.get("value") or 0))
        else:
            rows.sort(key=lambda r: -(r.get("value") or 0))

        return {
            "ok": True,
            "scope": "guru",
            "guru": {
                "id": g.get("id"),
                "nameKo": g.get("nameKo"),
                "fundShort": g.get("fundShort"),
                "reportDate": g.get("reportDate"),
                "totalValueLabel": g.get("totalValueLabel") or money_label(g.get("totalValue")),
            },
            "moveType": mt,
            "counts": counts,
            "totalMatching": len(rows),
            "returned": len(rows[:n]),
            "moves": rows[:n],
            "dataSource": bundle.source_label,
            "asOf": g.get("reportDate") or bundle.gurus13f.get("latestReportDate"),
        }

    # 시장 전체 이동 리더보드
    all_counts = {"new": 0, "increase": 0, "decrease": 0, "unchanged": 0, "sold_out": 0}
    rows = []
    for g in bundle.gurus13:
        base = _guru_min(g)
        for h in g.get("holdings") or []:
            if not isinstance(h, dict):
                continue
            c = str(h.get("change"))
            if c in all_counts:
                all_counts[c] += 1
            if not _wanted(c):
                continue
            row = _holding_row(h)
            row.update(base)
            row["change"] = c
            rows.append(row)
        sold_out = g.get("soldOut") or []
        all_counts["sold_out"] += len(sold_out)
        if _wanted("sold_out"):
            for s in sold_out:
                if isinstance(s, dict):
                    rows.append(_sold_out_row(bundle, g, s))

    _sort_rows(rows, "value" if mt != "decrease" else "value")
    return {
        "ok": True,
        "scope": "market",
        "moveType": mt,
        "counts": all_counts,
        "totalMatching": len(rows),
        "returned": len(rows[:n]),
        "moves": rows[:n],
        "dataSource": bundle.source_label,
        "asOf": bundle.gurus13f.get("latestReportDate"),
        "note": "시장 리더보드는 13F 상위 보유종목(구루당 최대 30종목) 기준 금액순입니다.",
    }


# ---------------------------------------------------------------------------
# 종목 해석·search_ticker_gurus
# ---------------------------------------------------------------------------


def resolve_stock(bundle: DataBundle, query: Any) -> dict[str, Any] | None:
    """티커·CUSIP·한글/영문 이름·발행사명으로 종목을 찾는다."""
    raw = str(query or "").strip()
    if not raw:
        return None
    q_t = normalize_ticker(raw)
    q_l = raw.lower()
    stocks = bundle.stocks_by_ticker
    ko = bundle.ko_by_ticker

    def _alt(ticker: str | None, issuer: str | None, s: dict[str, Any] | None) -> dict[str, Any]:
        s = s or {}
        return _compact(
            {
                "ticker": ticker,
                "issuer": issuer or s.get("issuer"),
                "holderCount": s.get("holderCount"),
                "totalValueLabel": s.get("totalValueLabel") or money_label(s.get("totalValue")),
            }
        )

    # 1) 정확한 티커
    if q_t in stocks:
        s = stocks[q_t]
        alts = []
        for t, other in stocks.items():
            if t != q_t and (str(other.get("issuer") or "").upper().startswith(str(s.get("issuer") or "").upper()[:6]) or t.startswith(q_t)):
                alts.append(_alt(t, other.get("issuer"), other))
            if len(alts) >= 5:
                break
        return {"ticker": q_t, "stock": s, "ko": ko.get(q_t), "matchedBy": "ticker", "alternatives": alts}
    if q_t in ko:
        return {
            "ticker": q_t,
            "stock": stocks.get(q_t),
            "ko": ko.get(q_t),
            "matchedBy": "ticker",
            "alternatives": [],
        }

    # 2) CUSIP
    st = bundle.stocks_by_cusip.get(raw) or bundle.stocks_by_cusip.get(q_t)
    if st:
        t = str(st.get("ticker") or "").strip().upper() or None
        return {"ticker": t, "stock": st, "ko": ko.get(t) if t else None, "matchedBy": "cusip", "alternatives": []}

    # 3) 한글·영문 이름 / 발행사명 부분 일치
    candidates: dict[str, dict[str, Any]] = {}

    def _add(ticker: str, s: dict[str, Any] | None, by: str, exact: bool) -> None:
        cur = candidates.get(ticker)
        score = (1 if exact else 0, int((s or {}).get("holderCount") or 0), float((s or {}).get("totalValue") or 0))
        if cur is None or score > cur["_score"]:
            candidates[ticker] = {"ticker": ticker, "stock": s, "by": by, "_score": score}

    for t, k in ko.items():
        names = [str(a).lower() for a in (k.get("ko") or [])] + [str(k.get("en") or "").lower(), t.lower()]
        for nm in names:
            if not nm:
                continue
            if q_l == nm:
                _add(t, stocks.get(t), "name", True)
                break
            if q_l in nm or (len(q_l) >= 2 and nm in q_l and len(nm) >= 2):
                _add(t, stocks.get(t), "name", False)

    for t, s in stocks.items():
        issuer = str(s.get("issuer") or "").lower()
        if q_l == t.lower():
            _add(t, s, "ticker", True)
        elif q_l in t.lower() or q_l in issuer:
            _add(t, s, "issuer", False)

    if not candidates:
        return None

    ranked = sorted(candidates.values(), key=lambda c: c["_score"], reverse=True)
    top = ranked[0]
    alts = [_alt(c["ticker"], (c["stock"] or {}).get("issuer"), c["stock"]) for c in ranked[1:6]]
    return {
        "ticker": top["ticker"],
        "stock": top["stock"],
        "ko": ko.get(top["ticker"]),
        "matchedBy": top["by"],
        "alternatives": alts,
    }


def _insider_anchor(bundle: DataBundle) -> date | None:
    latest: date | None = None
    for g in bundle.form4_gurus:
        info = g.get("form4") or {}
        for t in info.get("transactions") or []:
            d = parse_date(t.get("date"))
            if d and (latest is None or d > latest):
                latest = d
        d2 = parse_date(info.get("latestDate"))
        if d2 and (latest is None or d2 > latest):
            latest = d2
    return latest


def _tx_category(tx: dict[str, Any]) -> str:
    code = str(tx.get("code") or "").upper()
    return _CODE_CATEGORY.get(code, "other")


def _insider_rows(bundle: DataBundle, ticker: str | None = None, guru_id: str | None = None) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for g in bundle.form4_gurus:
        if guru_id and str(g.get("id")) != guru_id:
            continue
        info = g.get("form4") or {}
        g_ticker = str(info.get("ticker") or "").upper()
        if ticker and g_ticker != ticker:
            continue
        for tx in info.get("transactions") or []:
            if not isinstance(tx, dict):
                continue
            cat = _tx_category(tx)
            rows.append(
                {
                    "guruId": g.get("id"),
                    "nameKo": g.get("nameKo"),
                    "ticker": g_ticker or None,
                    "issuer": info.get("issuer"),
                    "relationship": info.get("relationship"),
                    "date": tx.get("date"),
                    "code": tx.get("code"),
                    "label": tx.get("label") or _CATEGORY_LABEL_KO.get(cat),
                    "category": cat,
                    "categoryKo": _CATEGORY_LABEL_KO.get(cat, cat),
                    "shares": tx.get("shares"),
                    "price": tx.get("price"),
                    "value": tx.get("value"),
                    "valueLabel": money_label(tx.get("value")),
                    "disposed": bool(tx.get("disposed")),
                    "sharesAfter": tx.get("sharesAfter"),
                    "derivative": bool(tx.get("derivative")),
                    "security": tx.get("security"),
                    "url": tx.get("url"),
                }
            )
    return rows


def search_ticker_gurus(
    bundle: DataBundle,
    query: str,
    limit: int = 15,
    include_insiders: bool = True,
    include_filings: bool = True,
    insider_days: int = 365,
    filing_limit: int = 5,
) -> dict[str, Any]:
    """특정 티커를 보유한 구루·겹침(Overlap)·예상 평단가·내부자 거래·13D 공시를 한 번에 조회한다."""
    res = resolve_stock(bundle, query)
    if not res or not res.get("ticker"):
        return {
            "ok": False,
            "error": "ticker_not_found",
            "message": f"'{query}' 에 해당하는 종목을 찾지 못했습니다. 티커(예: NVDA)나 한글 이름(예: 엔비디아)으로 다시 시도하세요.",
        }
    ticker = res["ticker"]
    stock = res.get("stock")
    ko = res.get("ko") or {}
    n = _clamp_limit(limit, default=15, upper=100)

    summary: dict[str, Any] = {"tracked": bool(stock)}
    holders_out: list[dict[str, Any]] = []

    if stock:
        holders = sorted(
            [h for h in (stock.get("holders") or []) if isinstance(h, dict)],
            key=lambda h: -(h.get("value") or 0),
        )
        total_val = float(stock.get("totalValue") or 0) or sum(float(h.get("value") or 0) for h in holders)

        # 가액 가중 예상 평단가·프리미엄
        e_w = e_avg = p_w = p_avg = 0.0
        est_values: list[float] = []
        change_counts = {"new": 0, "increase": 0, "decrease": 0, "unchanged": 0}
        for h in holders:
            c = str(h.get("change"))
            if c in change_counts:
                change_counts[c] += 1
            w = float(h.get("value") or 0)
            if h.get("estAvg") is not None:
                e_w += w
                e_avg += w * float(h.get("estAvg"))
                est_values.append(float(h.get("estAvg")))
            if h.get("premiumPct") is not None:
                p_w += w
                p_avg += w * float(h.get("premiumPct"))

        summary.update(
            {
                "tracked": True,
                "issuer": stock.get("issuer"),
                "titleOfClass": stock.get("titleOfClass"),
                "holderCount": stock.get("holderCount", len(holders)),
                "buyerCount": stock.get("buyers"),
                "sellerCount": stock.get("sellers"),
                "newBuyerCount": stock.get("newBuyers", change_counts["new"]),
                "changeCounts": change_counts,
                "totalValue": total_val,
                "totalValueLabel": stock.get("totalValueLabel") or money_label(total_val),
                "weightedEstAvg": round(e_avg / e_w, 2) if e_w > 0 else None,
                "weightedPremiumPct": round(p_avg / p_w, 1) if p_w > 0 else None,
                "estAvgMin": round(min(est_values), 2) if est_values else None,
                "estAvgMax": round(max(est_values), 2) if est_values else None,
                "estAvgNote": "예상 평단가는 구루별 최근 6분기 13F 보고 가액÷주식수로 추정한 값이며, 가액 가중 평균은 보유 구루들의 추정 평단가를 금액 비중으로 가중한 값입니다.",
            }
        )

        for h in holders[:n]:
            row = _compact(
                {
                    "guruId": h.get("guruId"),
                    "nameKo": h.get("nameKo"),
                    "fundShort": h.get("fundShort"),
                    "weightPct": pct(h.get("weight"), 2),
                    "change": h.get("change"),
                    "sharesDeltaPct": pct(h.get("sharesDelta"), 1),
                    "value": h.get("value"),
                    "valueLabel": money_label(h.get("value")),
                    "reportDate": h.get("reportDate"),
                    "estAvg": num(h.get("estAvg"), 2),
                    "premiumPct": h.get("premiumPct"),
                }
            )
            holders_out.append(row)
    else:
        summary.update({"tracked": False, "message": f"티커 {ticker} 는 구루픽 데이터의 13F 보유 종목(stocks)에 없습니다."})

    # 겹침(Overlap) 순위
    overlap_info = None
    ov = bundle.overlap_by_ticker.get(ticker)
    if ov:
        rank = next((i + 1 for i, o in enumerate(bundle.overlap) if o is ov), None)
        overlap_info = {
            "rank": rank,
            "holderCount": ov.get("holderCount"),
            "buyerCount": ov.get("buyerCount"),
            "newBuyerCount": ov.get("newBuyerCount"),
            "sellerCount": ov.get("sellerCount"),
            "totalValueLabel": ov.get("totalValueLabel") or money_label(ov.get("totalValue")),
            "ofTotal": len(bundle.overlap),
        }

    # 컨센서스(이번 분기 매수 구루)
    consensus_buyers: list[dict[str, Any]] = []
    cons = bundle.consensus_by_ticker.get(ticker)
    if cons:
        buyers = sorted([b for b in (cons.get("buyers") or []) if isinstance(b, dict)], key=lambda b: -(b.get("value") or 0))
        for b in buyers[: n]:
            consensus_buyers.append(
                _compact(
                    {
                        "guruId": b.get("guruId"),
                        "nameKo": b.get("nameKo"),
                        "fundShort": b.get("fundShort"),
                        "weightPct": pct(b.get("weight"), 2),
                        "change": b.get("change"),
                        "sharesDeltaPct": pct(b.get("sharesDelta"), 1),
                        "value": b.get("value"),
                        "valueLabel": money_label(b.get("value")),
                    }
                )
            )

    result: dict[str, Any] = {
        "ok": True,
        "query": query,
        "ticker": ticker,
        "matchedBy": res.get("matchedBy"),
        "name": _compact(
            {
                "koNames": ko.get("ko"),
                "enName": ko.get("en"),
                "sector": ko.get("sector"),
            }
        )
        or None,
        "summary": summary,
        "holders": holders_out,
        "holdersReturned": len(holders_out),
        "overlap": overlap_info,
        "consensusBuyers": consensus_buyers,
        "alternatives": res.get("alternatives") or [],
        "dataSource": bundle.source_label,
        "asOf": bundle.gurus13f.get("latestReportDate"),
    }

    if include_insiders:
        anchor = _insider_anchor(bundle)
        cutoff = anchor - timedelta(days=int(insider_days)) if (anchor and insider_days and insider_days > 0) else None
        txs = _insider_rows(bundle, ticker=ticker)
        recent = [t for t in txs if (d := parse_date(t.get("date"))) and (cutoff is None or d >= cutoff)]
        recent.sort(key=lambda t: (str(t.get("date") or ""), t.get("value") or 0), reverse=True)
        buys = [t for t in recent if t["category"] == "buy"]
        sells = [t for t in recent if t["category"] == "sell"]
        result["insiderSummary"] = {
            "days": insider_days,
            "asOf": anchor.isoformat() if anchor else None,
            "buyCount": len(buys),
            "buyValue": round(sum(float(t.get("value") or 0) for t in buys), 2),
            "buyValueLabel": money_label(sum(float(t.get("value") or 0) for t in buys)),
            "sellCount": len(sells),
            "sellValue": round(sum(float(t.get("value") or 0) for t in sells), 2),
            "sellValueLabel": money_label(sum(float(t.get("value") or 0) for t in sells)),
            "latestDate": recent[0]["date"] if recent else None,
        }
        result["insiderTrades"] = recent[:10]

    if include_filings:
        fl = []
        for f in bundle.fresh13d:
            ft = str(f.get("ticker") or "").upper()
            if ft == ticker or (not ft and str(f.get("issuer") or "").lower() in str(stock.get("issuer") if stock else "").lower()):
                fl.append(
                    _compact(
                        {
                            "guruId": f.get("guruId"),
                            "nameKo": f.get("nameKo"),
                            "form": f.get("form"),
                            "stance": f.get("stance"),
                            "filedDate": f.get("filedDate"),
                            "eventDate": f.get("eventDate"),
                            "percent": f.get("percent"),
                            "purposeKo": f.get("purposeKo"),
                            "url": f.get("url"),
                        }
                    )
                )
        fl.sort(key=lambda x: str(x.get("filedDate") or ""), reverse=True)
        result["filings"] = fl[: max(1, int(filing_limit))]

    return result


# ---------------------------------------------------------------------------
# get_insider_trades
# ---------------------------------------------------------------------------


def get_insider_trades(
    bundle: DataBundle,
    ticker: str | None = None,
    guru_id: str | None = None,
    side: str = "all",
    days: int = 180,
    limit: int = 25,
    include_derivative: bool = True,
) -> dict[str, Any]:
    """Form 4 내부자 매매 — 장내 매수(P)·매도(S) 등 거래를 필터링해 돌려준다."""
    side_raw = str(side or "all").strip().lower()
    side_norm = _SIDE_ALIASES.get(side_raw)
    if side_norm is None:
        return {
            "ok": False,
            "error": "invalid_side",
            "message": f"side 값이 올바르지 않습니다({side}). 사용 가능: all, buy, sell, award, tax, gift, option, disposal",
        }

    resolved_guru_id: str | None = None
    if guru_id:
        f4_index = bundle.form4_by_id
        if guru_id in f4_index:
            resolved_guru_id = guru_id
        else:
            q = str(guru_id).strip().lower()
            hit = None
            for g in bundle.form4_gurus:
                names = [str(g.get("id") or "").lower(), str(g.get("nameKo") or "").lower(), str(g.get("nameEn") or "").lower(), str(g.get("fundShort") or "").lower()]
                if any(q == nm or (q and q in nm) for nm in names if nm):
                    hit = str(g.get("id"))
                    break
            if not hit:
                return {
                    "ok": False,
                    "error": "guru_not_found",
                    "message": f"'{guru_id}' 에 해당하는 Form 4 내부자를 찾지 못했습니다. list_gurus(kind='form4') 로 id를 확인하세요.",
                }
            resolved_guru_id = hit

    ticker_norm = normalize_ticker(ticker) if ticker else None
    anchor = _insider_anchor(bundle)
    cutoff = anchor - timedelta(days=int(days)) if (anchor and days and days > 0) else None

    allowed = _SIDE_CATEGORIES[side_norm]
    rows = _insider_rows(bundle, ticker=ticker_norm, guru_id=resolved_guru_id)
    filtered: list[dict[str, Any]] = []
    for r in rows:
        if not include_derivative and r.get("derivative"):
            continue
        if allowed is not None and r["category"] not in allowed:
            continue
        d = parse_date(r.get("date"))
        if cutoff is not None and (d is None or d < cutoff):
            continue
        filtered.append(r)

    filtered.sort(key=lambda r: (str(r.get("date") or ""), float(r.get("value") or 0)), reverse=True)

    # 요약(필터 이후 전체 기준)
    cat_counts: dict[str, int] = {}
    cat_values: dict[str, float] = {}
    for r in filtered:
        c = r["category"]
        cat_counts[c] = cat_counts.get(c, 0) + 1
        cat_values[c] = cat_values.get(c, 0.0) + float(r.get("value") or 0.0)

    buy_value = cat_values.get("buy", 0.0)
    sell_value = cat_values.get("sell", 0.0)
    summary = {
        "tradeCount": len(filtered),
        "buyCount": cat_counts.get("buy", 0),
        "buyValue": round(buy_value, 2),
        "buyValueLabel": money_label(buy_value),
        "sellCount": cat_counts.get("sell", 0),
        "sellValue": round(sell_value, 2),
        "sellValueLabel": money_label(sell_value),
        "categoryCounts": cat_counts,
        "netBuyValue": round(buy_value - sell_value, 2),
        "netBuyValueLabel": money_label(buy_value - sell_value),
    }

    # 티커·방향별 집계 (buy/sell)
    agg: dict[tuple[str, str], dict[str, Any]] = {}
    for r in filtered:
        if r["category"] not in ("buy", "sell"):
            continue
        key = (str(r.get("ticker") or r.get("issuer") or "?"), r["category"])
        cur = agg.get(key)
        if cur is None:
            cur = {
                "ticker": r.get("ticker"),
                "issuer": r.get("issuer"),
                "side": r["category"],
                "guruId": r.get("guruId"),
                "nameKo": r.get("nameKo"),
                "relationship": r.get("relationship"),
                "count": 0,
                "shares": 0.0,
                "value": 0.0,
                "latestDate": r.get("date"),
            }
            agg[key] = cur
        cur["count"] += 1
        cur["shares"] += float(r.get("shares") or 0.0)
        cur["value"] += float(r.get("value") or 0.0)
        if str(r.get("date") or "") > str(cur.get("latestDate") or ""):
            cur["latestDate"] = r.get("date")

    by_ticker = sorted(agg.values(), key=lambda x: -x["value"])[:15]
    for b in by_ticker:
        b["value"] = round(b["value"], 2)
        b["valueLabel"] = money_label(b["value"])
        b["shares"] = int(b["shares"]) if float(b["shares"]).is_integer() else round(b["shares"], 2)

    n = _clamp_limit(limit, default=25, upper=200)
    return {
        "ok": True,
        "ticker": ticker_norm,
        "guruId": resolved_guru_id,
        "side": side_norm,
        "days": days,
        "asOf": anchor.isoformat() if anchor else None,
        "cutoff": cutoff.isoformat() if cutoff else None,
        "count": len(filtered),
        "returned": len(filtered[:n]),
        "summary": summary,
        "byTicker": by_ticker,
        "trades": filtered[:n],
        "dataSource": bundle.source_label,
        "note": "category buy=장내 매수(P), sell=장내 매도(S). award·tax·gift·option 은 보상·세금·증여 등 비시장 거래입니다. 기준일(asOf)은 Form 4 데이터의 최신 거래일입니다.",
    }


# ---------------------------------------------------------------------------
# get_activist_filings
# ---------------------------------------------------------------------------


def get_activist_filings(
    bundle: DataBundle,
    stance: str = "activist",
    days: int = 180,
    ticker: str | None = None,
    guru_id: str | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """FRESH 13D — 행동주의(SC 13D/13D/A) 공시 피드. stance='all' 이면 13G(패시브)도 포함."""
    stance_raw = str(stance or "activist").strip().lower()
    stance_norm = _STANCE_ALIASES.get(stance_raw)
    if stance_norm is None:
        return {"ok": False, "error": "invalid_stance", "message": f"stance 값이 올바르지 않습니다({stance}). 사용 가능: activist, passive, all"}

    raw_filings = bundle.fresh13d
    filed_dates = [d for f in raw_filings if (d := parse_date(f.get("filedDate")))]
    anchor = max(filed_dates) if filed_dates else today_kst()
    cutoff = anchor - timedelta(days=int(days)) if (days and days > 0) else None

    ticker_norm = normalize_ticker(ticker) if ticker else None
    ticker_raw = str(ticker or "").strip().lower()
    guru_q = str(guru_id or "").strip().lower()

    rows: list[dict[str, Any]] = []
    exact_guru_rows: list[dict[str, Any]] = []
    for f in raw_filings:
        if stance_norm != "all" and str(f.get("stance")) != stance_norm:
            continue
        d = parse_date(f.get("filedDate"))
        if cutoff is not None and (d is None or d < cutoff):
            continue
        if ticker_norm:
            if normalize_ticker(f.get("ticker")) != ticker_norm and ticker_raw not in str(f.get("issuer") or "").lower():
                continue
        is_exact_guru = False
        if guru_q:
            fields = [str(f.get("guruId") or "").lower(), str(f.get("nameKo") or "").lower(), str(f.get("fundShort") or "").lower()]
            is_exact_guru = guru_q in fields
            if not (is_exact_guru or any(guru_q in x for x in fields if x)):
                continue
        purpose = f.get("purpose")
        if isinstance(purpose, str) and len(purpose) > 400:
            purpose = purpose[:400] + "…"
        rows.append(
            _compact(
                {
                    "id": f.get("id"),
                    "guruId": f.get("guruId"),
                    "nameKo": f.get("nameKo"),
                    "fundShort": f.get("fundShort"),
                    "form": f.get("form"),
                    "stance": f.get("stance"),
                    "filedDate": f.get("filedDate"),
                    "eventDate": f.get("eventDate"),
                    "issuer": f.get("issuer"),
                    "ticker": f.get("ticker"),
                    "cusip": f.get("cusip"),
                    "percent": f.get("percent"),
                    "shares": f.get("shares"),
                    "below5": bool(f.get("below5")),
                    "purposeKo": f.get("purposeKo"),
                    "rule": f.get("rule"),
                    "purpose": purpose,
                    "url": f.get("url"),
                }
            )
        )
        if is_exact_guru:
            exact_guru_rows.append(rows[-1])

    if guru_q and exact_guru_rows:
        # guruId·이름 정확히 일치하는 공시가 있으면 부분 일치(예: son → paulson)는 버린다
        rows = exact_guru_rows
    rows.sort(key=lambda r: (str(r.get("filedDate") or ""), float(r.get("percent") or 0)), reverse=True)
    n = _clamp_limit(limit, default=20, upper=200)
    activist_total = sum(1 for f in raw_filings if f.get("stance") == "activist")
    passive_total = sum(1 for f in raw_filings if f.get("stance") == "passive")
    return {
        "ok": True,
        "stance": stance_norm,
        "days": days,
        "asOf": anchor.isoformat(),
        "cutoff": cutoff.isoformat() if cutoff else None,
        "count": len(rows),
        "returned": len(rows[:n]),
        "totals": {"activist": activist_total, "passive": passive_total, "all": len(raw_filings)},
        "filings": rows[:n],
        "dataSource": bundle.source_label,
        "note": "activist=SC 13D/13D/A(행동주의 지분 공시), passive=SC 13G/13G/A(패시브). percent 는 발행사 지분율(%).",
    }


# ---------------------------------------------------------------------------
# get_macro_pulse
# ---------------------------------------------------------------------------


def get_macro_pulse(
    bundle: DataBundle,
    include_fomc: bool = True,
    fomc_limit: int = 4,
    today: date | None = None,
) -> dict[str, Any]:
    """주요 거시경제 지표 요약 — 연방기금 목표금리·CPI·미국 2년물·FOMC 일정."""
    m = bundle.macro or {}
    fed = m.get("fedFunds") or {}
    cpi = m.get("cpi") or {}
    t2 = m.get("treasury2y") or {}

    lower = num(fed.get("lower"), 2)
    upper = num(fed.get("upper"), 2)
    mid = round((lower + upper) / 2, 3) if (lower is not None and upper is not None) else None
    fed_out = {
        "lower": lower,
        "upper": upper,
        "mid": mid,
        "targetRange": f"{lower:.2f}–{upper:.2f}%" if (lower is not None and upper is not None) else None,
        "effectiveDate": fed.get("effectiveDate"),
        "asOfDate": fed.get("asOfDate"),
        "source": fed.get("source"),
        "url": fed.get("url"),
    }
    yoy = num(cpi.get("yoyPct"), 2)
    mom = num(cpi.get("momPct"), 2)
    cpi_out = {
        "yoyPct": yoy,
        "momPct": mom,
        "period": cpi.get("period"),
        "index": num(cpi.get("index"), 3),
        "source": cpi.get("source"),
        "url": cpi.get("url"),
    }
    t2_out = {
        "yieldPct": num(t2.get("yieldPct"), 2),
        "prevYieldPct": num(t2.get("prevYieldPct"), 2),
        "changeBp": num(t2.get("changeBp"), 1),
        "date": t2.get("date"),
        "source": t2.get("source"),
        "url": t2.get("url"),
    }
    real = round(mid - yoy, 2) if (mid is not None and yoy is not None) else None

    today = today or today_kst()
    fomc_all = [f for f in (m.get("fomc") or []) if isinstance(f, dict)]
    upcoming = [f for f in fomc_all if (d := parse_date(f.get("end"))) and d >= today]
    next_fomc = None
    if upcoming:
        f0 = upcoming[0]
        start_d = parse_date(f0.get("start"))
        end_d = parse_date(f0.get("end"))
        next_fomc = {
            "start": f0.get("start"),
            "end": f0.get("end"),
            "label": f0.get("label"),
            "hasProjections": bool(f0.get("sep")),
            "daysUntilStart": (start_d - today).days if start_d else None,
            "daysUntilEnd": (end_d - today).days if end_d else None,
        }

    summary: list[str] = []
    if fed_out["targetRange"]:
        eff = f" · {fed_out['effectiveDate']} 시행" if fed_out.get("effectiveDate") else ""
        summary.append(f"연방기금 목표금리 {fed_out['targetRange']} (중간값 {mid:.3f}%){eff}")
    if yoy is not None:
        mom_txt = f", 전월비 {mom:+.2f}%" if mom is not None else ""
        summary.append(f"미국 CPI 전년비 {yoy:+.2f}%{mom_txt} ({cpi_out.get('period')})")
    if t2_out["yieldPct"] is not None:
        bp = f", 전일 대비 {t2_out['changeBp']:+.1f}bp" if t2_out["changeBp"] is not None else ""
        summary.append(f"미국 2년물 국채 {t2_out['yieldPct']:.2f}%{bp} ({t2_out.get('date')})")
    if real is not None:
        summary.append(f"실질 정책금리(목표금리 중간값 − CPI) {real:+.2f}%p")
    if next_fomc:
        summary.append(
            f"다음 FOMC: {next_fomc.get('label') or next_fomc.get('start')} ({next_fomc.get('daysUntilStart')}일 뒤 시작)"
            + (" · 점도표 발표" if next_fomc.get("hasProjections") else "")
        )

    out: dict[str, Any] = {
        "ok": True,
        "updatedAt": m.get("updatedAt"),
        "fedFunds": fed_out,
        "cpi": cpi_out,
        "treasury2y": t2_out,
        "derived": {"realPolicyRatePct": real},
        "summary": summary,
        "sources": m.get("sources") or {},
        "dataSource": bundle.source_label,
    }
    if include_fomc:
        out["nextFomc"] = next_fomc
        out["fomc"] = upcoming[: _clamp_limit(fomc_limit, default=4, upper=20)] if upcoming else fomc_all[: _clamp_limit(fomc_limit, default=4, upper=20)]
        out["fomcSource"] = m.get("fomcSource")
    return out


# ---------------------------------------------------------------------------
# screen_conviction_picks
# ---------------------------------------------------------------------------


def screen_conviction_picks(
    bundle: DataBundle,
    min_gurus: int = 3,
    require_insider_buy: bool = False,
    insider_days: int = 180,
    change: str = "buy",
    limit: int = 15,
) -> dict[str, Any]:
    """복수 구루 중복 보유(Overlap) + 내부자 장내 매수(Form 4 P)를 결합한 컨빅션 스크리닝."""
    try:
        min_g = max(1, int(min_gurus))
    except (TypeError, ValueError):
        min_g = 3
    change_norm = str(change or "buy").strip().lower()
    if change_norm in ("buy", "매수", "순매수"):
        change_norm = "buy"
    elif change_norm in ("new", "신규", "신규매수"):
        change_norm = "new"
    elif change_norm in ("any", "all", "전체"):
        change_norm = "any"
    else:
        return {"ok": False, "error": "invalid_change", "message": f"change 값이 올바르지 않습니다({change}). 사용 가능: buy, new, any"}

    anchor = _insider_anchor(bundle)
    cutoff = anchor - timedelta(days=int(insider_days)) if (anchor and insider_days and insider_days > 0) else None
    # 티커별 내부자 장내 매수(P) 집계
    insider_buys: dict[str, list[dict[str, Any]]] = {}
    for r in _insider_rows(bundle):
        if r["category"] != "buy":
            continue
        d = parse_date(r.get("date"))
        if cutoff is not None and (d is None or d < cutoff):
            continue
        insider_buys.setdefault(str(r.get("ticker") or "").upper(), []).append(r)

    picks: list[dict[str, Any]] = []
    for o in bundle.overlap:
        ticker = str(o.get("ticker") or "").upper()
        holder_count = int(o.get("holderCount") or 0)
        if holder_count < min_g:
            continue
        buyer_count = int(o.get("buyerCount") or 0)
        new_buyer_count = int(o.get("newBuyerCount") or 0)
        seller_count = int(o.get("sellerCount") or 0)

        if change_norm == "buy" and not (buyer_count > seller_count or new_buyer_count > 0):
            continue
        if change_norm == "new" and new_buyer_count <= 0:
            continue

        buys = insider_buys.get(ticker, [])
        insider_value = sum(float(b.get("value") or 0) for b in buys)
        insider_count = len(buys)
        if require_insider_buy and insider_count == 0:
            continue

        # 예상 평단가(보유 구루 estAvg 가액 가중)
        holders = [h for h in (o.get("holders") or []) if isinstance(h, dict)]
        e_w = e_avg = p_w = p_avg = 0.0
        for h in holders:
            w = float(h.get("value") or 0)
            if h.get("estAvg") is not None:
                e_w += w
                e_avg += w * float(h.get("estAvg"))
            if h.get("premiumPct") is not None:
                p_w += w
                p_avg += w * float(h.get("premiumPct"))
        weighted_est = round(e_avg / e_w, 2) if e_w > 0 else None
        weighted_prem = round(p_avg / p_w, 1) if p_w > 0 else None

        score = buyer_count * 2.0 + new_buyer_count * 3.0 + min(holder_count, 50) * 1.0
        insider_bonus = 0.0
        if insider_count:
            insider_bonus = round(8.0 + min(insider_value / 1e6, 20.0) * 0.5, 1)
        score = round(score + insider_bonus, 1)

        buyers_brief = [
            _compact(
                {
                    "nameKo": b.get("nameKo"),
                    "relationship": b.get("relationship"),
                    "date": b.get("date"),
                    "code": b.get("code"),
                    "shares": b.get("shares"),
                    "price": b.get("price"),
                    "value": b.get("value"),
                    "valueLabel": b.get("valueLabel"),
                }
            )
            for b in sorted(buys, key=lambda x: str(x.get("date") or ""), reverse=True)[:6]
        ]

        reasons = [
            f"구루 {holder_count}명 보유 · 이번 분기 매수 {buyer_count} / 매도 {seller_count}" + (f" · 신규 {new_buyer_count}명" if new_buyer_count else ""),
        ]
        if insider_count:
            who = ", ".join(f"{b['nameKo']}({b.get('relationship') or b.get('ticker')})" for b in buyers_brief[:2])
            reasons.append(f"내부자 장내 매수 {insider_count}건 · {money_label(insider_value)} — {who}")
        if weighted_est is not None:
            reasons.append(f"가액 가중 예상 평단가 ${weighted_est:,.2f} (현재가 괴리 {weighted_prem:+.1f}%)" if weighted_prem is not None else f"가액 가중 예상 평단가 ${weighted_est:,.2f}")

        picks.append(
            _compact(
                {
                    "ticker": o.get("ticker"),
                    "issuer": o.get("issuer"),
                    "holderCount": holder_count,
                    "buyerCount": buyer_count,
                    "newBuyerCount": new_buyer_count,
                    "sellerCount": seller_count,
                    "totalValue": o.get("totalValue"),
                    "totalValueLabel": o.get("totalValueLabel") or money_label(o.get("totalValue")),
                    "weightedEstAvg": weighted_est,
                    "weightedPremiumPct": weighted_prem,
                    "insiderBuy": insider_count > 0,
                    "insiderBuyCount": insider_count,
                    "insiderBuyValue": round(insider_value, 2),
                    "insiderBuyValueLabel": money_label(insider_value),
                    "insiderBuyers": buyers_brief,
                    "convictionScore": score,
                    "insiderBonus": insider_bonus,
                    "reasons": reasons,
                }
            )
        )

    picks.sort(key=lambda p: (-p["convictionScore"], -float(p.get("totalValue") or 0)))
    for i, p in enumerate(picks, 1):
        p["rank"] = i

    n = _clamp_limit(limit, default=15, upper=100)
    return {
        "ok": True,
        "criteria": {
            "minGurus": min_g,
            "requireInsiderBuy": bool(require_insider_buy),
            "insiderDays": insider_days,
            "change": change_norm,
            "scoreFormula": "buyerCount×2 + newBuyerCount×3 + min(holderCount,50)×1 + insiderBonus(내부자 장내 매수: 8 + min(매수금액/$1M,20)×0.5)",
        },
        "asOf": bundle.gurus13f.get("latestReportDate"),
        "insiderAsOf": anchor.isoformat() if anchor else None,
        "count": len(picks),
        "returned": len(picks[:n]),
        "picks": picks[:n],
        "dataSource": bundle.source_label,
        "note": "출처: 13F Overlap(복수 구루 공동 보유) + Form 4 장내 매수(P). 투자 조언이 아닌 공시 기반 스크리닝입니다.",
    }
