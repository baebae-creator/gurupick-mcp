"""list_gurus · get_guru_portfolio — 구루 목록·검색·정렬·포트폴리오·예상 평단가·Form 4 인물."""

from __future__ import annotations

from gurupick_mcp import analytics


def test_list_gurus_all_13f_and_form4(bundle):
    res = analytics.list_gurus(bundle, limit=200)
    assert res["ok"] is True
    assert res["total"] == 123  # 13F 83 + Form 4 40
    assert res["count"] == 123
    assert res["gurus"][0]["id"] == "simons"  # 13F rank 1
    kinds = {g["kind"] for g in res["gurus"]}
    assert kinds == {"13f", "form4"}

    only13 = analytics.list_gurus(bundle, kind="13f", limit=200)
    assert only13["total"] == 83
    assert all(g["kind"] == "13f" for g in only13["gurus"])
    buffett = next(g for g in only13["gurus"] if g["id"] == "buffett")
    assert buffett["nameKo"] == "워런 버핏"
    assert buffett["cagr"] == 19.9
    assert buffett["totalValueLabel"].startswith("$")
    assert buffett["topHolding"]["ticker"]
    assert buffett["return13f"]["oneYear"] is not None

    only4 = analytics.list_gurus(bundle, kind="form4", limit=200)
    assert only4["total"] == 40
    assert all(g["kind"] == "form4" for g in only4["gurus"])
    assert only4["gurus"][0]["id"] == "musk"  # 시가총액 1위
    musk = only4["gurus"][0]
    assert musk["form4Ticker"] == "TSLA"
    assert musk["relationship"] == "CEO"
    assert musk["marketValueLabel"] == "$273.6B"


def test_list_gurus_query_sort_limit(bundle):
    q = analytics.list_gurus(bundle, query="버핏")
    assert q["total"] == 1 and q["gurus"][0]["id"] == "buffett"

    q2 = analytics.list_gurus(bundle, query="berkshire")
    assert any(g["id"] == "buffett" for g in q2["gurus"])

    q3 = analytics.list_gurus(bundle, query="tsla")
    assert any(g["kind"] == "form4" and g["id"] == "musk" for g in q3["gurus"])

    by_cagr = analytics.list_gurus(bundle, sort="cagr", limit=5)
    assert [g["id"] for g in by_cagr["gurus"][:2]] == ["simons", "robertson"]
    assert by_cagr["gurus"][0]["cagr"] == 39.1

    by_aum = analytics.list_gurus(bundle, sort="totalValue", kind="13f", limit=5)
    vals = [g["totalValue"] for g in by_aum["gurus"]]
    assert vals == sorted(vals, reverse=True)
    assert "buffett" in [g["id"] for g in by_aum["gurus"]]

    by_name = analytics.list_gurus(bundle, sort="name", kind="13f", limit=2)
    assert by_name["count"] == 2

    limited = analytics.list_gurus(bundle, limit=5)
    assert len(limited["gurus"]) == 5 and limited["total"] == 123

    assert analytics.list_gurus(bundle, query="존재하지않음")["total"] == 0


def test_find_guru_variants(bundle):
    assert analytics.find_guru(bundle, "buffett")["guru"]["id"] == "buffett"
    assert analytics.find_guru(bundle, "Warren Buffett")["guru"]["id"] == "buffett"
    assert analytics.find_guru(bundle, "버핏")["guru"]["id"] == "buffett"
    assert analytics.find_guru(bundle, "Berkshire")["guru"]["id"] == "buffett"
    assert analytics.find_guru(bundle, "Renaissance")["guru"]["id"] == "simons"
    assert analytics.find_guru(bundle, "musk")["kind"] == "form4"
    assert analytics.find_guru(bundle, "없는사람") is None


def test_get_guru_portfolio_basic_fields_and_method(bundle):
    res = analytics.get_guru_portfolio(bundle, "buffett", limit=5)
    assert res["ok"] is True
    assert res["kind"] == "13f"
    g = res["guru"]
    assert g["id"] == "buffett" and g["nameKo"] == "워런 버핏"
    assert g["reportDate"] == "2026-09-30"
    assert g["totalValue"] == 304196581325
    assert len(res["holdings"]) == 5
    assert res["returned"] == 5
    assert res["counts"]["unchanged"] + res["counts"]["new"] + res["counts"]["increase"] + res["counts"]["decrease"] == 30

    h0 = res["holdings"][0]
    assert h0["weightPct"] == max(h["weightPct"] for h in res["holdings"])
    assert h0["valueLabel"].startswith("$")
    assert "estAvg" in h0
    assert "premiumPct" in h0
    assert res["method"]["estAvg"]
    assert "soldOut" in res
    assert res["otherMatches"] == []


def test_get_guru_portfolio_sort_and_filters(bundle):
    by_value = analytics.get_guru_portfolio(bundle, "simons", limit=30, sort="value")
    vals = [h["value"] for h in by_value["holdings"]]
    assert vals == sorted(vals, reverse=True)

    new_only = analytics.get_guru_portfolio(bundle, "simons", change="new")
    assert new_only["filteredCount"] == new_only["counts"]["new"] == 2
    assert all(h["change"] == "new" for h in new_only["holdings"])

    inc = analytics.get_guru_portfolio(bundle, "buffett", change="increase")
    assert all(h["change"] == "increase" for h in inc["holdings"])
    assert inc["filteredCount"] == inc["counts"]["increase"] == 4

    by_est = analytics.get_guru_portfolio(bundle, "simons", limit=5, sort="estAvg")
    ests = [h.get("estAvg") or 0 for h in by_est["holdings"]]
    assert ests == sorted(ests, reverse=True)

    by_prem = analytics.get_guru_portfolio(bundle, "simons", limit=5, sort="premium")
    prems = [h.get("premiumPct") if h.get("premiumPct") is not None else -1e9 for h in by_prem["holdings"]]
    assert prems == sorted(prems, reverse=True)

    tick = analytics.get_guru_portfolio(bundle, "buffett", ticker="AAPL", include_sold_out=False)
    assert tick["filteredCount"] >= 1
    assert all("apple" in h["issuer"].lower() or h.get("ticker") == "AAPL" for h in tick["holdings"])
    assert "soldOut" not in tick

    sold = analytics.get_guru_portfolio(bundle, "simons", limit=1, sold_out_limit=3)
    assert sold["soldOutCount"] == 8
    assert len(sold["soldOut"]) == 3
    assert sold["soldOut"][0]["change"] == "sold_out"
    assert "prevValue" in sold["soldOut"][0]
    assert sold["soldOut"][0]["sharesDeltaPct"] == -100.0

    # 한국어 이름 해석
    ko = analytics.get_guru_portfolio(bundle, "버핏", limit=1)
    assert ko["ok"] is True and ko["guru"]["id"] == "buffett"


def test_get_guru_portfolio_errors(bundle):
    missing = analytics.get_guru_portfolio(bundle, "nobody-xyz")
    assert missing["ok"] is False and missing["error"] == "guru_not_found"

    bad = analytics.get_guru_portfolio(bundle, "buffett", change="bogus")
    assert bad["ok"] is False and bad["error"] == "invalid_change"


def test_get_guru_portfolio_form4_guru(bundle):
    res = analytics.get_guru_portfolio(bundle, "musk", limit=3)
    assert res["ok"] is True and res["kind"] == "form4"
    assert res["guru"]["form4Ticker"] == "TSLA"
    f4 = res["form4"]
    assert f4["ticker"] == "TSLA"
    assert f4["issuer"] == "Tesla, Inc."
    assert f4["relationship"] == "CEO"
    assert len(f4["transactions"]) >= 3
    assert res["holdings"][0]["ticker"] == "TSLA"
    assert "get_insider_trades" in res["message"]


def test_get_guru_portfolio_no13f_guru(bundle):
    res = analytics.get_guru_portfolio(bundle, "robertson")
    assert res["ok"] is True
    assert res["guru"]["no13f"] is True
    assert res["holdings"] == []
    assert res["guru"]["dataNote"]


def test_guru_profile_with_13f_nt_note(bundle):
    res = analytics.get_guru_portfolio(bundle, "ackman", limit=2)
    assert res["ok"] is True
    assert res["guru"]["reportDate"] == "2026-03-31"
    assert "13F-NT" in res["guru"]["dataNote"]
