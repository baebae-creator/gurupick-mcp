"""get_guru_moves — 신규 매수·비중 확대·축소·전량 매도(구루별 / 시장 리더보드)."""

from __future__ import annotations

from gurupick_mcp import analytics


def test_market_new_buys_leaderboard(bundle):
    res = analytics.get_guru_moves(bundle, move_type="new", limit=10)
    assert res["ok"] is True and res["scope"] == "market"
    assert res["counts"]["new"] == 198
    assert res["counts"]["increase"] == 785
    assert res["counts"]["decrease"] == 716
    assert res["totalMatching"] == 198
    assert res["returned"] == 10
    assert all(m["change"] == "new" for m in res["moves"])
    vals = [m["value"] for m in res["moves"]]
    assert vals == sorted(vals, reverse=True)
    first = res["moves"][0]
    assert first["guruId"] and first["nameKo"] and first["fundShort"]
    assert first["valueLabel"].startswith("$")


def test_market_sold_out_and_buy(bundle):
    sold = analytics.get_guru_moves(bundle, move_type="sold_out", limit=5)
    assert sold["ok"] is True
    assert sold["counts"]["sold_out"] == sum(len(g.get("soldOut") or []) for g in bundle.gurus13)
    assert all(m["change"] == "sold_out" for m in sold["moves"])
    assert sold["totalMatching"] == sold["counts"]["sold_out"]
    prev = [m["prevValue"] for m in sold["moves"]]
    assert prev == sorted(prev, reverse=True)

    buy = analytics.get_guru_moves(bundle, move_type="buy", limit=5)
    assert buy["moveType"] == "buy"
    assert buy["totalMatching"] == buy["counts"]["new"] + buy["counts"]["increase"]
    assert all(m["change"] in ("new", "increase") for m in buy["moves"])


def test_guru_moves_simons(bundle):
    new = analytics.get_guru_moves(bundle, guru_id="simons", move_type="new", limit=10)
    assert new["ok"] is True and new["scope"] == "guru"
    assert new["guru"]["id"] == "simons"
    assert new["totalMatching"] == 2
    assert {m["ticker"] for m in new["moves"]} == {"SPCX", "BAC"}
    assert all(m["change"] == "new" and m["weightPct"] is not None for m in new["moves"])

    sold = analytics.get_guru_moves(bundle, guru_id="simons", move_type="sold_out", limit=3)
    assert sold["totalMatching"] == 8
    assert sold["returned"] == 3
    assert all(m["change"] == "sold_out" and m["valueLabel"].startswith("$") for m in sold["moves"])
    assert sold["moves"][0]["prevValue"] >= sold["moves"][1]["prevValue"]

    inc = analytics.get_guru_moves(bundle, guru_id="simons", move_type="increase", limit=50)
    assert inc["totalMatching"] == inc["counts"]["increase"] == 14
    assert all(m["change"] == "increase" for m in inc["moves"])

    dec = analytics.get_guru_moves(bundle, guru_id="simons", move_type="decrease", limit=5, sort="delta")
    assert dec["totalMatching"] == dec["counts"]["decrease"]
    deltas = [m["sharesDeltaPct"] for m in dec["moves"]]
    assert deltas == sorted(deltas, reverse=True)


def test_guru_moves_all_and_korean(bundle):
    res = analytics.get_guru_moves(bundle, guru_id="버핏", move_type="all", limit=50)
    assert res["ok"] is True
    assert res["counts"]["unchanged"] == 19
    assert res["totalMatching"] == res["counts"]["new"] + res["counts"]["increase"] + res["counts"]["decrease"] + res["counts"]["sold_out"] == 11
    assert all(m["change"] != "unchanged" for m in res["moves"])


def test_guru_moves_errors(bundle):
    bad = analytics.get_guru_moves(bundle, move_type="teleport")
    assert bad["ok"] is False and bad["error"] == "invalid_move_type"

    missing = analytics.get_guru_moves(bundle, guru_id="nobody")
    assert missing["ok"] is False and missing["error"] == "guru_not_found"

    form4 = analytics.get_guru_moves(bundle, guru_id="musk")
    assert form4["ok"] is False and form4["error"] == "not_13f_guru"
    assert "get_insider_trades" in form4["message"]
