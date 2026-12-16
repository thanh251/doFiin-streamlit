import json
from datetime import UTC, date, datetime
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pandas as pd
import pytest

from app.analytics.engine import backtest, build_analysis, optimize
from app.dashboard_charts import chart_payload
from app.dashboard_market import mark_analysis
from dashboard.client import load_portfolios
from tests.test_dashboard_charts import snapshot


@pytest.mark.parametrize("interval", ["1s", "1min"])
def test_chart_ignores_assets_from_other_portfolios(interval):
    index = pd.date_range("2024-01-03T15:00Z", periods=3, freq="s" if interval == "1s" else "min")
    frame = pd.DataFrame(
        {"AAPL": [100, 101, 102], "MSFT": [100, 102, 104], "QQQ": [None, None, None]}, index=index
    )
    result = chart_payload(frame, snapshot(), interval, index[-1].to_pydatetime(), raw_prices=True)
    assert result["series"][-1]["portfolio"] == pytest.approx(101)
    assert {r["symbol"] for r in result["assets"]} == {"AAPL"}


def new_symbol_run():
    now = datetime(2024, 1, 4, 16, tzinfo=UTC)
    prices = pd.DataFrame(
        {"NEW": [None, None], "SPY": [100.0, 101.0]},
        index=pd.to_datetime(["2024-01-02", "2024-01-03"]),
    )
    trades = [
        dict(
            symbol="NEW",
            side="BUY",
            quantity="1",
            price="100",
            fee="0",
            date="2024-01-04",
            executed_at="2024-01-04T15:00:00Z",
        )
    ]
    result = build_analysis(
        prices,
        {"NEW": 0},
        {"SPY": 1},
        date(2024, 1, 2),
        transactions=trades,
        purchase_date=date(2024, 1, 2),
        initial_capital=1000,
    )
    result["metadata"] = {}
    result["snapshot"]["live_reference"] = {"SPY": dict(base=100, last_raw=101, last_adjusted=101)}
    run = SimpleNamespace(
        result=result,
        parameters=dict(
            end_date="2024-01-04", risk_free_rate=0.02, short_window=20, long_window=50
        ),
    )
    return run, now


def test_live_new_symbol_without_daily_reference_uses_real_raw_quote():
    run, now = new_symbol_run()
    result, marked = mark_analysis(run, {"NEW": (110, now), "SPY": (102, now)}, now)
    assert marked
    assert result["ledger"]["portfolio_value"] == 1010
    assert result["series"][-1]["portfolio"] == 101
    assert result["factors"][0]["weight"] == pytest.approx(110 / 1010)
    json.dumps(result, allow_nan=False)


def test_live_missing_held_price_returns_history_with_warning_not_nan():
    run, now = new_symbol_run()
    result, marked = mark_analysis(run, {"SPY": (102, now)}, now)
    assert not marked
    assert result["metadata"]["partial_quotes"]
    assert "NEW" in result["metadata"]["warnings"][-1]
    assert result["series"] == run.result["series"]
    json.dumps(result, allow_nan=False)


def test_sold_asset_missing_history_does_not_block_current_allocation_strategies():
    days = pd.bdate_range("2024-01-02", periods=4)
    prices = pd.DataFrame(
        {
            "AAPL": [100.0, 101.0, 102.0, 103.0],
            "NEW": [None, 100.0, 101.0, 102.0],
            "SPY": [100.0, 101.0, 102.0, 103.0],
        },
        index=days,
    )
    trades = [
        dict(
            symbol="NEW",
            side=side,
            quantity="1",
            price=price,
            fee="0",
            date=day,
            executed_at=day + "T15:00:00Z",
        )
        for side, price, day in [("BUY", "100", "2024-01-03"), ("SELL", "101", "2024-01-04")]
    ]
    result = build_analysis(
        prices,
        {"AAPL": 0.5, "NEW": 0},
        {"SPY": 1},
        days[0].date(),
        transactions=trades,
        purchase_date=days[0].date(),
        initial_capital=1000,
    )
    snap = result["snapshot"]
    strategy = backtest(snap, "BUY_AND_HOLD", 1000, 0, 0, "NONE", 0.02)
    assert len(strategy["series"]) == 4
    proposal = optimize(snap, 0.02)
    assert [r["symbol"] for r in proposal["weights"]] == ["AAPL"]
    assert snap["symbols"] == ["AAPL", "NEW"]  # Reporting history is preserved.
    snap["prices"][0][0] = None
    with pytest.raises(ValueError, match="Chưa có đủ"):
        backtest(snap, "BUY_AND_HOLD", 1000, 0, 0, "NONE", 0.02)


@pytest.mark.parametrize("count", [0, 51, 100, 205])
def test_portfolio_loader_reads_every_page(count):
    rows = [dict(id=str(i), name=f"Portfolio {i}") for i in range(count)]
    calls = []

    def request(method, path):
        calls.append(path)
        query = parse_qs(urlparse(path).query)
        offset, limit = int(query["offset"][0]), int(query["limit"][0])
        return rows[offset : offset + limit]

    assert load_portfolios(SimpleNamespace(request=request)) == rows
    assert len(calls) == count // 100 + 1
