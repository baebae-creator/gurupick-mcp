"""search_ticker_gurus · resolve_stock — 티커 보유 구루·겹침·예상 평단가·내부자·13D."""

from __future__ import annotations

from gurupick_mcp import analytics


def test_search_ticker_nvda_full_payload(bundle):
    res = analytics.search_ticker_gurus(bundle, "NVDA", limit=5)
    assert res["ok"] is True
    assert res["ticker"] == "NVDA" and res["matchedBy"] == "ticker"
    s = res["summary"]
    assert s["tracked"] is True
    assert s["issuer"] == "NVIDIA CORPORATION"
    assert s["holderCount"] == 32
    assert s["buyerCount"] == 20 and s["sellerCount"] == 11
    assert s["newBuyerCount"] == 1
    assert s["totalValueLabel"].startswith("$")
    # 예상 평단가: 가중 평균이 최소·최대 사이
    assert s["estAvgMin"] <= s["weightedEstAvg"] <= s["estAvgMax"]
    assert s["weightedPremiumPct"] is not None
    assert s["estAvgNote"]

    assert len(res["holders"]) == 5
    vals = [h["value"] for h in res["holders"]]
    assert vals == sorted(vals, reverse=True)
    h0 = res["holders"][0]
    assert h0["guruId"] and h0["nameKo"] and h0["fundShort"]
    assert h0["weightPct"] is not None and h0["change"] in ("new", "increase", "decrease", "unchanged")
    assert "estAvg" in h0

    ov = res["overlap"]
    assert ov["holderCount"] == 32
    assert ov["rank"] is not None and 1 <= ov["rank"] <= 60

    assert res["name"]["sector"] == "Technology"
    assert "엔비디아" in res["name"]["koNames"]

    ins = res["insiderSummary"]
    assert ins["asOf"] == "2026-12-17"
    assert ins["buyCount"] == 0  # 엔비디아 경영진은 최근 1년 장내 매수 없음
    assert ins["sellCount"] == 0  # 대부분 증여(G)·세금 원천징수(F)
    assert res["insiderTrades"] == [] or isinstance(res["insiderTrades"], list)
    assert isinstance(res["filings"], list)


def test_search_ticker_korean_name_and_aliases(bundle):
    ko = analytics.search_ticker_gurus(bundle, "엔비디아", limit=3, include_insiders=False, include_filings=False)
    assert ko["ok"] is True and ko["ticker"] == "NVDA" and ko["matchedBy"] == "name"
    assert "insiderTrades" not in ko

    google = analytics.search_ticker_gurus(bundle, "알파벳", include_insiders=False, include_filings=False)
    assert google["ticker"] == "GOOGL"

    apple = analytics.search_ticker_gurus(bundle, "애플", limit=2, include_insiders=False, include_filings=False)
    assert apple["ticker"] == "AAPL"
    assert apple["summary"]["holderCount"] == 17


def test_resolve_stock_cusip_issuer_ticker_variants(bundle):
    # BRK.B → BRK-B
    brk = analytics.search_ticker_gurus(bundle, "BRK.B", limit=2, include_insiders=False, include_filings=False)
    assert brk["ok"] is True and brk["ticker"] == "BRK-B"
    assert any(a["ticker"] == "BRK-A" for a in brk["alternatives"])

    # 발행사명 부분 일치
    by_issuer = analytics.resolve_stock(bundle, "nvidia")
    assert by_issuer["ticker"] == "NVDA"

    # CUSIP (NVDA 67066G104)
    nvda_cusip = bundle.stocks_by_ticker["NVDA"]["cusip"]
    by_cusip = analytics.resolve_stock(bundle, nvda_cusip)
    assert by_cusip["ticker"] == "NVDA" and by_cusip["matchedBy"] == "cusip"

    # 소문자·$ 표기
    assert analytics.resolve_stock(bundle, "$nvda ")["ticker"] == "NVDA"


def test_search_ticker_untracked_and_unknown(bundle):
    # koSymbols 에는 있지만 13F 보유종목에는 없는 티커
    untracked = analytics.search_ticker_gurus(bundle, "ASML", include_insiders=False, include_filings=False)
    assert untracked["ok"] is True
    assert untracked["ticker"] == "ASML"
    assert untracked["summary"]["tracked"] is False
    assert untracked["holders"] == []

    missing = analytics.search_ticker_gurus(bundle, "ZZZZQQ")
    assert missing["ok"] is False and missing["error"] == "ticker_not_found"


def test_search_ticker_filings_and_consensus(bundle):
    res = analytics.search_ticker_gurus(bundle, "SYM", limit=5)
    assert res["ok"] is True
    assert any(f["nameKo"] == "손정의" and f["form"].startswith("SC 13D") for f in res["filings"])

    amzn = analytics.search_ticker_gurus(bundle, "AMZN", limit=3, include_insiders=True, include_filings=False)
    assert amzn["consensusBuyers"]
    vals = [b["value"] for b in amzn["consensusBuyers"]]
    assert vals == sorted(vals, reverse=True)
    assert amzn["overlap"]["holderCount"] == 43
    # 최근 1년 내부자: 베이조스·재시 매도
    assert amzn["insiderSummary"]["sellCount"] >= 1
