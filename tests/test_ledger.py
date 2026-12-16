from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from app.analytics.engine import build_analysis
from app.dashboard_charts import chart_payload
from app.dashboard_market import mark_analysis
from app.ledger import initial_model, replay, summary, value_model


def trade(symbol, side, quantity, price, when, fee="0"):
    return dict(
        symbol=symbol,
        side=side,
        quantity=str(quantity),
        price=str(price),
        fee=fee,
        executed_at=when,
        date=when[:10],
    )


def model(transactions=()):
    return initial_model(pd.DataFrame(), {}, date(2024, 1, 2), 1000, list(transactions))


def test_average_cost_partial_sale_new_asset_and_closed_position():
    trades = [
        trade("AAPL", "BUY", 4, 100, "2024-01-02T15:00:00Z", "2"),
        trade("AAPL", "BUY", 2, 110, "2024-01-02T16:00:00Z", "2"),
        trade("AAPL", "SELL", 3, 120, "2024-01-03T15:00:00Z", "1"),
        trade("NVDA", "BUY", 1, 200, "2024-01-03T16:00:00Z", "1"),
    ]
    book = summary(model(trades), {"AAPL": 130, "NVDA": 210})
    assert book["cash"] == 534
    apple, nvidia = book["positions"]
    assert apple["quantity"] == 3
    assert apple["average_cost"] == 104
    assert apple["realized_pnl"] == 47
    assert apple["unrealized_pnl"] == 78
    assert nvidia["cost_basis"] == 201
    assert book["portfolio_value"] == 1134
    assert book["realized_pnl"] + book["unrealized_pnl"] == book["portfolio_value"] - 1000
    trades += [trade("AAPL", "SELL", 3, 130, "2024-01-04T15:00:00Z")]
    closed = summary(model(trades), {"NVDA": 210})
    assert closed["portfolio_value"] == 1134
    assert closed["positions"][0]["market_value"] == 0
    assert closed["positions"][0]["unrealized_pnl"] == 0


def test_reject_oversell_and_overspend():
    for side, quantity, price, error in [("SELL", 1, 100, "shares"), ("BUY", 11, 100, "cash")]:
        with pytest.raises(ValueError, match=error):
            replay(model([trade("AAPL", side, quantity, price, "2024-01-02T15:00:00Z")]))


def test_timestamp_valuation_no_lookahead_and_missing_unheld_history():
    times = pd.date_range("2024-01-02T15:00:00Z", periods=4, freq="s")
    prices = pd.DataFrame({"NEW": [None, None, 100, 110]}, index=times)
    journal = model([trade("NEW", "BUY", 2, 100, times[2].isoformat(), "1")])
    nav, _ = value_model(prices, journal)
    assert nav.tolist() == [1000, 1000, 999, 1019]
    prices.iloc[3, 0] = None
    nav, _ = value_model(prices, journal)
    assert pd.isna(nav.iloc[-1])


def test_daily_analysis_preserves_history_before_new_asset_and_first_day_fee():
    days = pd.date_range("2024-01-02", periods=3, freq="B")
    prices = pd.DataFrame({"NEW": [None, 100, 110], "SPY": [100, 101, 102]}, index=days)
    trades = [trade("NEW", "BUY", 2, 100, "2024-01-03T15:00:00Z", "1")]
    result = build_analysis(
        prices,
        {"NEW": 0},
        {"SPY": 1},
        days[0].date(),
        transactions=trades,
        purchase_date=days[0].date(),
        initial_capital=1000,
    )
    assert [r["portfolio"] for r in result["series"]] == pytest.approx([100, 99.9, 101.9])
    assert result["ledger"]["positions"][0]["quantity"] == 2
    assert result["metrics"]["total_return"] == pytest.approx(0.019)
    first = build_analysis(
        prices.iloc[1:2],
        {},
        {},
        days[1].date(),
        transactions=trades,
        purchase_date=days[1].date(),
        initial_capital=1000,
    )
    assert first["metrics"]["total_return"] == pytest.approx(-0.001)
    assert first["series"][0]["drawdown"] == pytest.approx(-0.001)
    assert first["metrics"]["annualized_return"] is None


def test_intraday_and_live_use_quantities_cash_not_target_weights():
    now = datetime(2024, 1, 3, 16, tzinfo=UTC)
    days = pd.date_range("2024-01-02", periods=2, freq="B")
    prices = pd.DataFrame({"AAPL": [100, 110], "SPY": [100, 101]}, index=days)
    trades = [
        trade("AAPL", "BUY", 2, 100, "2024-01-02T15:00:00Z", "1"),
        trade("AAPL", "SELL", 1, 110, "2024-01-03T15:00:00Z", "1"),
    ]
    result = build_analysis(
        prices,
        {"AAPL": 0},
        {"SPY": 1},
        days[0].date(),
        transactions=trades,
        purchase_date=days[0].date(),
        initial_capital=1000,
    )
    result["metadata"] = {}
    snap = result["snapshot"]
    snap["live_reference"] = {
        s: dict(
            base=prices[s].iloc[0], last_raw=prices[s].iloc[-1], last_adjusted=prices[s].iloc[-1]
        )
        for s in prices
    }
    run = SimpleNamespace(
        result=result,
        parameters=dict(
            end_date="2024-01-03", risk_free_rate=0.02, short_window=20, long_window=50
        ),
    )
    marked, updated = mark_analysis(run, {"AAPL": (120, now), "SPY": (102, now)}, now)
    assert updated
    assert marked["ledger"]["cash"] == 908
    assert marked["ledger"]["portfolio_value"] == 1028
    assert marked["metrics"]["total_return"] == pytest.approx(0.028)
    assert marked["factors"][0]["weight"] == pytest.approx(120 / 1028)
    index = pd.date_range("2024-01-03T14:59:59Z", periods=3, freq="s")
    bars = pd.DataFrame({"AAPL": [110, 110, 120], "SPY": [101, 101, 101]}, index=index)
    payload = chart_payload(bars, snap, "1s", index[-1].to_pydatetime())
    # Sale fee reduces NAV at its execution second, subsequent gains use one remaining share.
    assert [r["portfolio"] for r in payload["series"]] == pytest.approx(
        [100, 1018 / 1019 * 100, 1028 / 1019 * 100]
    )


def test_cash_portfolio_buy_new_asset_sell_all_versioning(client, auth, instrument_ids):
    day = date.today() - timedelta(days=10)
    created = client.post(
        "/api/v1/portfolios",
        headers=auth,
        json=dict(
            name="Dynamic",
            start_in_cash=True,
            allocations=[],
            purchase_date=day.isoformat(),
            initial_capital="1000",
        ),
    )
    assert created.status_code == 201, created.text
    pid = created.json()["id"]
    path = f"/api/v1/portfolios/{pid}"
    buy = dict(
        instrument_id=instrument_ids["NVDA"],
        side="BUY",
        quantity="2",
        price="100",
        fee="1",
        date=day.isoformat(),
        executed_at=f"{day}T15:00:00Z",
    )
    body = dict(expected_version=1, transactions=[buy])
    preview = client.post(path + "/transactions/preview", headers=auth, json=body)
    assert preview.status_code == 200, preview.text
    assert preview.json()["cash"] == 799
    assert client.get(path, headers=auth).json()["current_version"] == 1
    saved = client.put(path + "/transactions", headers=auth, json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["current_version"] == 2
    sell = dict(buy, side="SELL", price="110", executed_at=f"{day}T16:00:00Z")
    saved = client.put(
        path + "/transactions",
        headers=auth,
        json=dict(expected_version=2, transactions=[buy, sell]),
    )
    assert saved.status_code == 200, saved.text
    book = client.get(path + "/ledger", headers=auth).json()
    assert book["cash"] == 1018
    assert book["portfolio_value"] == 1018
    assert book["realized_pnl"] == 18
    assert book["unrealized_pnl"] == 0
    assert client.get(path + "/versions/1", headers=auth).json()["transactions"] == []
    assert client.put(path + "/transactions", headers=auth, json=body).status_code == 409
    invalid = dict(buy, executed_at=f"{day}T15:00:00")
    assert (
        client.post(
            path + "/transactions/preview",
            headers=auth,
            json=dict(expected_version=3, transactions=[invalid]),
        ).status_code
        == 422
    )


def test_live_subscription_includes_trade_after_latest_daily_bar():
    days = pd.date_range("2024-01-02", periods=2, freq="B")
    prices = pd.DataFrame({"NEW": [90, 100], "SPY": [100, 101]}, index=days)
    journal = [trade("NEW", "BUY", 2, 105, "2024-01-04T15:00:00Z")]
    result = build_analysis(
        prices,
        {"NEW": 0},
        {"SPY": 1},
        days[0].date(),
        transactions=journal,
        purchase_date=days[0].date(),
        initial_capital=1000,
    )
    assert result["ledger"]["positions"] == []
    assert result["snapshot"]["active_symbols"] == ["NEW", "SPY"]


def test_cash_only_analysis_needs_no_market_price():
    days = pd.date_range("2024-01-02", periods=2, freq="B")
    result = build_analysis(pd.DataFrame(index=days), {}, {}, days[0].date(), initial_capital=1000)
    assert result["ledger"]["portfolio_value"] == 1000
    assert [r["portfolio"] for r in result["series"]] == [100, 100]
    assert result["metrics"]["total_return"] == 0
    assert result["factors"] == []


def test_one_session_cash_live_response_is_json_serializable():
    import json

    now = datetime(2024, 1, 3, 16, tzinfo=UTC)
    prices = pd.DataFrame({"SPY": [100.0]}, index=pd.DatetimeIndex(["2024-01-03"]))
    result = build_analysis(prices, {}, {"SPY": 1}, now.date(), initial_capital=1000)
    result["metadata"] = {}
    result["snapshot"]["live_reference"] = {
        "SPY": dict(base=100.0, last_raw=100.0, last_adjusted=100.0)
    }
    run = SimpleNamespace(
        result=result,
        parameters=dict(
            end_date="2024-01-03", risk_free_rate=0.02, short_window=20, long_window=50
        ),
    )
    marked, updated = mark_analysis(run, {"SPY": (101.0, now)}, now)
    assert updated
    assert marked["signals"]["series"][-1]["share"] is None
    assert marked["metrics"]["annualized_return"] is None
    json.dumps(marked, allow_nan=False)
