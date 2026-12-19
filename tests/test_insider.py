"""get_insider_trades — Form 4 내부자 매수/매도·기간·거래코드 필터."""

from __future__ import annotations

from gurupick_mcp import analytics


def test_insider_buys_last_180_days(bundle):
    res = analytics.get_insider_trades(bundle, side="buy", days=180, limit=20)
    assert res["ok"] is True
    assert res["side"] == "buy"
    assert res["asOf"] == "2026-12-17"
    assert res["cutoff"] == "2026-06-20"
    assert res["count"] == 3
    assert all(t["category"] == "buy" and t["code"] == "P" for t in res["trades"])
    assert {t["ticker"] for t in res["trades"]} == {"INTC", "UBER"}
    s = res["summary"]
    assert s["buyCount"] == 3 and s["sellCount"] == 0
    assert 29_000_000 < s["buyValue"] < 30_000_000
    assert s["netBuyValue"] == s["buyValue"]

    by_t = res["byTicker"]
    assert by_t[0]["ticker"] == "INTC"
    assert by_t[0]["nameKo"] == "립부 탄"
    assert by_t[0]["count"] == 2
    assert by_t[0]["side"] == "buy"
    assert sum(b["value"] for b in by_t) == round(s["buyValue"], 2)


def test_insider_ticker_and_guru_filters(bundle):
    amd = analytics.get_insider_trades(bundle, ticker="amd", side="sell", days=60)
    assert amd["ok"] is True and amd["ticker"] == "AMD"
    assert amd["count"] == 9
    assert all(t["nameKo"] == "리사 수" and t["category"] == "sell" and t["code"] == "S" for t in amd["trades"])
    dates = [t["date"] for t in amd["trades"]]
    assert dates == sorted(dates, reverse=True)
    assert all(d >= "2026-10-18" for d in dates)

    lipbu = analytics.get_insider_trades(bundle, guru_id="lipbu", side="buy")
    assert lipbu["guruId"] == "lipbu"
    assert lipbu["count"] == 2
    assert lipbu["summary"]["buyValueLabel"] == "$19.7M"
    assert all(t["nameKo"] == "립부 탄" for t in lipbu["trades"])

    ko = analytics.get_insider_trades(bundle, guru_id="립부 탄")
    assert ko["guruId"] == "lipbu" and ko["count"] >= 2

    none = analytics.get_insider_trades(bundle, ticker="INTC", side="buy", days=30)
    assert none["count"] == 0 and none["trades"] == []


def test_insider_side_categories_and_derivative(bundle):
    all_tx = analytics.get_insider_trades(bundle, days=3650, limit=200)
    assert all_tx["count"] > 300
    assert "buy" in all_tx["summary"]["categoryCounts"]
    assert "sell" in all_tx["summary"]["categoryCounts"]
    assert "tax" in all_tx["summary"]["categoryCounts"]

    tax = analytics.get_insider_trades(bundle, side="세금", days=3650, limit=200)
    assert tax["count"] > 0 and all(t["category"] == "tax" and t["code"] == "F" for t in tax["trades"])

    option = analytics.get_insider_trades(bundle, side="option", days=3650, limit=200)
    assert option["count"] > 0 and all(t["code"] in ("M", "C") for t in option["trades"])

    with_deriv = analytics.get_insider_trades(bundle, days=3650, limit=500, include_derivative=True)
    without = analytics.get_insider_trades(bundle, days=3650, limit=500, include_derivative=False)
    assert with_deriv["count"] > without["count"]
    assert all(not t["derivative"] for t in without["trades"])


def test_insider_errors(bundle):
    bad = analytics.get_insider_trades(bundle, side="sideways")
    assert bad["ok"] is False and bad["error"] == "invalid_side"

    missing = analytics.get_insider_trades(bundle, guru_id="nobody")
    assert missing["ok"] is False and missing["error"] == "guru_not_found"
