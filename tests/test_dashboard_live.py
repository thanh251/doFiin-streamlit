from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from app.analytics.engine import build_analysis
from app.dashboard_market import DashboardMarket, mark_analysis
from dashboard.client import APIError
from dashboard.refresh import analysis_for


@pytest.fixture
def model_run():
    now = datetime(2025, 6, 10, 15, tzinfo=UTC)
    days = pd.bdate_range(end=now.date(), periods=100)
    prices = pd.DataFrame(
        {"AAPL": np.linspace(100, 120, 100), "SPY": np.linspace(100, 110, 100)}, index=days
    )
    result = build_analysis(prices, {"AAPL": 0.5}, "SPY", days[50].date())
    result["metadata"] = {"last_date": days[-1].date().isoformat()}
    result["snapshot"]["live_reference"] = {
        s: {
            "base": result["snapshot"]["base_prices"][s],
            "last_raw": float(prices[s].iloc[-1]),
            "last_adjusted": float(prices[s].iloc[-1]),
        }
        for s in prices
    }
    return SimpleNamespace(
        result=result,
        parameters={
            "end_date": now.date().isoformat(),
            "risk_free_rate": 0.02,
            "short_window": 20,
            "long_window": 50,
        },
    ), now


def test_live_metrics_update_without_adding_a_session_per_tick(model_run):
    run, now = model_run
    quotes = {"AAPL": (132, now), "SPY": (111, now)}
    first, marked = mark_analysis(run, quotes, now)
    assert marked
    assert first["metrics"]["total_return"] > run.result["metrics"]["total_return"]
    assert first["factors"][0]["weight"] > run.result["factors"][0]["weight"]
    assert len(first["series"]) == len(run.result["series"])
    second, _ = mark_analysis(
        run, dict(quotes, AAPL=(135, now + timedelta(seconds=5))), now + timedelta(seconds=5)
    )
    assert len(second["series"]) == len(first["series"])
    assert second["metrics"]["total_return"] > first["metrics"]["total_return"]
    assert first["metadata"]["provisional"]
    assert not first["metadata"]["partial_quotes"]
    assert "provisional" not in run.result["metadata"]
    assert "snapshot" not in first
    assert sum(item["count"] for item in first["return_distribution"]) == len(first["series"]) - 1


def test_stale_future_and_historical_quotes_never_labelled_live(model_run):
    run, now = model_run
    for timestamp in (
        now - timedelta(minutes=10),
        now + timedelta(minutes=10),
        now - timedelta(days=1),
    ):
        result, marked = mark_analysis(run, {"AAPL": (132, timestamp)}, now)
        assert not marked
        assert result["metrics"] == run.result["metrics"]
        assert "provisional" not in result["metadata"]
    run.parameters["end_date"] = (now - timedelta(days=1)).date().isoformat()
    assert not mark_analysis(run, {"AAPL": (132, now)}, now)[1]


def test_missing_quote_is_explicitly_partial(model_run):
    run, now = model_run
    result, marked = mark_analysis(run, {"AAPL": (132, now)}, now)
    assert marked
    assert result["metadata"]["partial_quotes"]
    assert result["metrics"]["benchmark_return"] == pytest.approx(
        run.result["metrics"]["benchmark_return"]
    )


def test_new_trading_date_appends_only_one_daily_point(model_run):
    run, now = model_run
    now += timedelta(days=1)
    run.parameters["end_date"] = now.date().isoformat()
    result, marked = mark_analysis(run, {"AAPL": (132, now), "SPY": (111, now)}, now)
    assert marked
    assert len(result["series"]) == len(run.result["series"]) + 1
    assert result["series"][-1]["date"] == now.date().isoformat()


def test_last_trade_cache_yields_to_newer_websocket_trade(monkeypatch):
    now = datetime.now(UTC)
    calls = []
    streamed = {}
    stream = SimpleNamespace(
        subscribe=lambda symbols: None, snapshot=lambda symbols: ("live", streamed)
    )
    market = DashboardMarket(
        SimpleNamespace(alpaca_api_key="test", alpaca_api_secret="test"), stream
    )

    def provider(*args, **kwargs):
        calls.append(kwargs)
        return SimpleNamespace(
            raise_for_status=lambda: None,
            json=lambda: {"trades": {"AAPL": {"p": 120, "t": now.isoformat()}}},
        )

    monkeypatch.setattr("app.dashboard_market.requests.get", provider)
    assert market.snapshot({"AAPL"})[1]["AAPL"][0] == 120
    streamed["AAPL"] = (121, now + timedelta(seconds=1))
    assert market.snapshot({"AAPL"})[1]["AAPL"][0] == 121
    assert len(calls) == 1
    assert calls[0]["params"]["feed"] == "iex"


def test_auto_refresh_reuses_snapshot_and_invalidates_on_version_change():
    calls, cache = [], {}

    def request(*args):
        calls.append(args)
        return {"id": str(len(calls))}

    api = SimpleNamespace(request=request)
    payload = {"portfolio_version_id": "v1"}
    assert analysis_for(api, cache, payload, 1)[0]["id"] == "1"
    assert analysis_for(api, cache, payload, 1)[0]["id"] == "1"
    assert len(calls) == 1
    assert analysis_for(api, cache, dict(payload, portfolio_version_id="v2"), 1)[0]["id"] == "2"
    assert analysis_for(api, cache, payload, 2)[0]["id"] == "3"


def test_refresh_failure_has_cooldown():
    calls, cache = [], {}

    def unavailable(*args):
        calls.append(args)
        raise APIError("Provider offline")

    api = SimpleNamespace(request=unavailable)
    for _ in range(2):
        with pytest.raises(APIError, match="offline"):
            analysis_for(api, cache, {}, 1)
    assert len(calls) == 1


def test_comparison_request_accepts_more_than_ten_portfolios():
    from uuid import uuid4

    from app.dashboard_api import ChartSeriesInput, LiveComparisonInput

    ids = [uuid4() for _ in range(15)]
    assert LiveComparisonInput(run_ids=ids).run_ids == ids
    assert ChartSeriesInput(run_ids=ids, interval="1min").run_ids == ids
