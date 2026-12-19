"""get_activist_filings — FRESH 13D 행동주의 공시 피드."""

from __future__ import annotations

from gurupick_mcp import analytics


def test_activist_default_filters_13d(bundle):
    res = analytics.get_activist_filings(bundle, limit=50)
    assert res["ok"] is True
    assert res["stance"] == "activist"
    assert res["asOf"] == "2026-12-16"
    assert res["totals"] == {"activist": 25, "passive": 55, "all": 80}
    assert res["count"] == 25
    assert all(f["stance"] == "activist" and f["form"].startswith("SC 13D") for f in res["filings"])
    dates = [f["filedDate"] for f in res["filings"]]
    assert dates == sorted(dates, reverse=True)
    top = res["filings"][0]
    assert top["filedDate"] == "2026-12-11"
    assert top["ticker"] == "SYM"
    assert top["nameKo"] == "손정의"
    assert top["percent"] == 30.4
    assert top["purposeKo"]
    assert top["url"].startswith("https://www.sec.gov/")


def test_activist_passive_all_and_limit(bundle):
    passive = analytics.get_activist_filings(bundle, stance="passive", limit=200)
    assert passive["count"] == 55
    assert all(f["stance"] == "passive" and "13G" in f["form"] for f in passive["filings"])

    everything = analytics.get_activist_filings(bundle, stance="all", limit=200)
    assert everything["count"] == 80

    limited = analytics.get_activist_filings(bundle, stance="all", limit=3)
    assert limited["returned"] == 3 and limited["count"] == 80


def test_activist_ticker_guru_days_filters(bundle):
    sym = analytics.get_activist_filings(bundle, ticker="sym")
    assert sym["count"] == 1 and sym["filings"][0]["nameKo"] == "손정의"

    by_guru = analytics.get_activist_filings(bundle, guru_id="son")
    assert by_guru["count"] >= 1 and all(f["guruId"] == "son" for f in by_guru["filings"])

    recent = analytics.get_activist_filings(bundle, stance="all", days=30, limit=200)
    assert 0 < recent["count"] < 80
    assert all(f["filedDate"] >= recent["cutoff"] for f in recent["filings"])


def test_activist_invalid_stance(bundle):
    bad = analytics.get_activist_filings(bundle, stance="neutral")
    assert bad["ok"] is False and bad["error"] == "invalid_stance"
