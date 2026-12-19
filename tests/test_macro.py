"""get_macro_pulse — 연방기금·CPI·미국 2년물·FOMC 일정 요약."""

from __future__ import annotations

from datetime import date

from gurupick_mcp import analytics


def test_macro_pulse_fields(bundle):
    res = analytics.get_macro_pulse(bundle, today=date(2026, 12, 19))
    assert res["ok"] is True
    assert res["updatedAt"].startswith("2026-12-18")

    fed = res["fedFunds"]
    assert fed["lower"] == 4.0 and fed["upper"] == 4.25
    assert fed["mid"] == 4.125
    assert fed["targetRange"] == "4.00–4.25%"
    assert fed["effectiveDate"] == "2026-12-10"

    cpi = res["cpi"]
    assert cpi["yoyPct"] == 3.73 and cpi["momPct"] == -0.08
    assert cpi["period"] == "2026-11"

    t2 = res["treasury2y"]
    assert t2["yieldPct"] == 4.71 and t2["changeBp"] == 4.0 and t2["date"] == "2026-12-16"

    # 실질 정책금리 = 목표금리 중간값 − CPI 전년비
    assert res["derived"]["realPolicyRatePct"] == round(4.125 - 3.73, 2)

    nxt = res["nextFomc"]
    assert nxt["start"] == "2027-01-26" and nxt["end"] == "2027-01-27"
    assert nxt["daysUntilStart"] == 38
    assert len(res["fomc"]) == 4
    assert res["fomcSource"].startswith("https://www.federalreserve.gov/")

    assert len(res["summary"]) == 5
    assert any("4.00–4.25%" in line for line in res["summary"])
    assert any("CPI" in line for line in res["summary"])
    assert any("FOMC" in line for line in res["summary"])
    assert res["sources"]["fedFunds"].startswith("https://fred.stlouisfed.org/")


def test_macro_pulse_without_fomc_and_after_meetings(bundle):
    res = analytics.get_macro_pulse(bundle, include_fomc=False)
    assert "fomc" not in res and "nextFomc" not in res
    assert res["fedFunds"]["targetRange"] == "4.00–4.25%"

    # 모든 FOMC 일정이 지난 날짜면 nextFomc 는 None
    late = analytics.get_macro_pulse(bundle, today=date(2028, 1, 1))
    assert late["nextFomc"] is None
    assert not any("다음 FOMC" in line for line in late["summary"])
