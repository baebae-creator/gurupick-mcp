"""screen_conviction_picks — 복수 구루 중복 보유 + 내부자 장내 매수 결합 스크리닝."""

from __future__ import annotations

from gurupick_mcp import analytics


def test_conviction_default_screen(bundle):
    res = analytics.screen_conviction_picks(bundle, min_gurus=3, limit=50)
    assert res["ok"] is True
    assert res["criteria"]["minGurus"] == 3
    assert res["criteria"]["change"] == "buy"
    assert res["asOf"] == "2026-09-30"
    assert res["insiderAsOf"] == "2026-12-17"
    assert res["count"] > 10
    picks = res["picks"]
    assert picks[0]["rank"] == 1
    # 점수 내림차순
    scores = [p["convictionScore"] for p in picks]
    assert scores == sorted(scores, reverse=True)
    # 모든 픽은 min_gurus 이상 보유 + 매수 우위(또는 신규 매수)
    for p in picks:
        assert p["holderCount"] >= 3
        assert p["buyerCount"] > p["sellerCount"] or p["newBuyerCount"] > 0
        assert p["reasons"]
        assert p["totalValueLabel"].startswith("$")
        assert "weightedEstAvg" in p

    # 점수 공식 검증 (내부자 매수 없는 종목)
    amzn = next(p for p in picks if p["ticker"] == "AMZN")
    expected = amzn["buyerCount"] * 2 + amzn["newBuyerCount"] * 3 + min(amzn["holderCount"], 50) * 1
    assert amzn["insiderBuy"] is False
    assert amzn["convictionScore"] == expected
    assert amzn["insiderBuyCount"] == 0
    assert 0 <= amzn["weightedPremiumPct"] < 100


def test_conviction_insider_buy_bonus_and_require(bundle):
    res = analytics.screen_conviction_picks(bundle, min_gurus=3, insider_days=180, limit=50)
    intc = next(p for p in res["picks"] if p["ticker"] == "INTC")
    assert intc["insiderBuy"] is True
    assert intc["insiderBuyCount"] == 2
    assert intc["insiderBuyValueLabel"].startswith("$19.7M")
    assert intc["insiderBuyers"][0]["nameKo"] == "립부 탄"
    assert intc["insiderBuyers"][0]["relationship"] == "CEO"
    base = intc["buyerCount"] * 2 + intc["newBuyerCount"] * 3 + min(intc["holderCount"], 50)
    assert intc["insiderBonus"] == round(8.0 + min(intc["insiderBuyValue"] / 1e6, 20.0) * 0.5, 1)
    assert intc["convictionScore"] == round(base + intc["insiderBonus"], 1)
    assert any("내부자" in r for r in intc["reasons"])

    required = analytics.screen_conviction_picks(bundle, min_gurus=3, require_insider_buy=True, insider_days=180, limit=50)
    assert required["count"] == 1
    assert required["picks"][0]["ticker"] == "INTC"

    # 기간을 10년으로 넓히면 머스크의 테슬라 장내 매수(2025-09)까지 잡혀 종목이 늘어난다
    wider = analytics.screen_conviction_picks(bundle, min_gurus=3, require_insider_buy=True, insider_days=3650, limit=50)
    assert wider["count"] > required["count"]
    assert "TSLA" in [p["ticker"] for p in wider["picks"]]
    assert all(p["insiderBuy"] for p in wider["picks"])


def test_conviction_new_and_any_change_and_min_gurus(bundle):
    new_only = analytics.screen_conviction_picks(bundle, change="new", min_gurus=3, limit=100)
    assert new_only["count"] > 0
    assert all(p["newBuyerCount"] > 0 for p in new_only["picks"])

    any_all = analytics.screen_conviction_picks(bundle, change="any", min_gurus=3, limit=100)
    buy_all = analytics.screen_conviction_picks(bundle, change="buy", min_gurus=3, limit=100)
    assert any_all["count"] >= buy_all["count"]

    strict = analytics.screen_conviction_picks(bundle, min_gurus=10, limit=100)
    assert strict["count"] < any_all["count"]
    assert all(p["holderCount"] >= 10 for p in strict["picks"])

    limited = analytics.screen_conviction_picks(bundle, limit=2)
    assert len(limited["picks"]) == 2 and limited["returned"] == 2


def test_conviction_invalid_change(bundle):
    bad = analytics.screen_conviction_picks(bundle, change="sideways")
    assert bad["ok"] is False and bad["error"] == "invalid_change"
