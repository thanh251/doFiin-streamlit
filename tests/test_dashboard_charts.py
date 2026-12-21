from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pandas as pd
import pytest

from app.dashboard_charts import SecondPrices, alpaca_trades, chart_payload


def snapshot():
    return {
        "symbols": ["AAPL"],
        "weights": [0.5],
        "benchmark_weights": {"MSFT": 0.25},
        "base_prices": {"AAPL": 100, "MSFT": 100},
        "dates": ["2024-01-01"],
        "live_reference": {s: {"last_adjusted": 100, "last_raw": 100} for s in ["AAPL", "MSFT"]},
    }


def test_second_series_rebases_holdings_cash_and_preserves_gaps():
    index = pd.date_range("2024-01-03T15:00Z", periods=5, freq="s")
    frame = pd.DataFrame(
        {"AAPL": [100, 120, None, 110, 999], "MSFT": [100, 104, None, 108, 999]}, index=index
    )
    result = chart_payload(frame, snapshot(), "1s", index[-2].to_pydatetime())
    assert result["interval"] == "1s"
    assert result["series"][0]["portfolio"] == 100
    assert result["series"][1]["portfolio"] == pytest.approx(110)
    assert result["series"][1]["benchmark"] == pytest.approx(101)
    assert result["series"][2]["portfolio"] is None
    assert result["series"][-1]["portfolio"] == pytest.approx(105)
    assert result["series"][-1]["drawdown"] == pytest.approx(105 / 110 - 1)
    assert len(result["series"]) == 4  # Future trade is excluded.


def test_minute_chart_keeps_empty_minutes_and_labels_old_session():
    index = pd.to_datetime(["2024-01-03T15:00Z", "2024-01-03T15:02Z"])
    frame = pd.DataFrame({"AAPL": [100, 110], "MSFT": [100, 104]}, index=index)
    result = chart_payload(frame, snapshot(), "1min", datetime(2024, 1, 6, tzinfo=UTC))
    assert result["stale"]
    assert len(result["series"]) == 3
    assert result["series"][1]["portfolio"] is None
    assert result["series"][0]["portfolio"] == 100


def test_second_history_uses_trades_and_follows_all_pages(monkeypatch):
    calls = []
    now = datetime(2024, 1, 3, 15, tzinfo=UTC)

    def request(url, *, params, headers, timeout):
        calls.append((url, dict(params)))
        payload = (
            {"trades": {"AAPL": [{"t": now.isoformat(), "p": 123}]}, "next_page_token": "next"}
            if len(calls) == 1
            else {"trades": {"MSFT": [{"t": now.isoformat(), "p": 234}]}}
        )
        return SimpleNamespace(raise_for_status=lambda: None, json=lambda: payload)

    monkeypatch.setattr("app.dashboard_charts.requests.get", request)
    records = alpaca_trades(
        {"AAPL", "MSFT"},
        SimpleNamespace(alpaca_api_key="test", alpaca_api_secret="test"),
        now - timedelta(minutes=15),
        now,
    )
    assert len(records) == 2
    assert calls[0][0].endswith("/stocks/trades")
    assert calls[0][1]["feed"] == "iex"
    assert calls[1][1]["page_token"] == "next"
    assert "timeframe" not in calls[0][1]


def test_seconds_merge_real_ticks_no_backfill_and_reuse_rest_cache(monkeypatch):
    now = datetime(2024, 1, 3, 15, 0, 4, tzinfo=UTC)
    start = now.replace(second=0)
    calls = []

    def history(*args):
        calls.append(args)
        return [
            (pd.Timestamp(start + timedelta(seconds=0.2)), "AAPL", 100),
            (pd.Timestamp(start + timedelta(seconds=2.2)), "MSFT", 200),
        ]

    stream = SimpleNamespace(
        subscribe=lambda symbols: None,
        history_snapshot=lambda symbols, since: {
            "AAPL": [(101, start + timedelta(seconds=2.5)), (999, now + timedelta(seconds=5))]
        },
    )
    monkeypatch.setattr("app.dashboard_charts.alpaca_trades", history)
    service = SecondPrices(SimpleNamespace(), stream)
    frame = service.get({"AAPL", "MSFT"}, now)
    assert pd.isna(frame.loc[start + timedelta(seconds=1), "MSFT"])
    assert frame.loc[start + timedelta(seconds=3), "AAPL"] == 101
    assert frame.index.max() <= now
    service.get({"MSFT", "AAPL"}, now)
    assert len(calls) == 1


def test_no_seconds_history_does_not_substitute_minutes(monkeypatch):
    monkeypatch.setattr("app.dashboard_charts.alpaca_trades", lambda *args: [])
    stream = SimpleNamespace(
        subscribe=lambda symbols: None, history_snapshot=lambda symbols, since: {}
    )
    with pytest.raises(ValueError, match="không tạo"):
        SecondPrices(SimpleNamespace(), stream).get({"AAPL"}, datetime.now(UTC))


def test_chart_controls_share_data_without_sharing_selected_intervals():
    from dashboard.chart_controls import ChartData

    calls = []

    def request(method, path, payload):
        calls.append(payload)
        return {
            "results": [
                {"id": run_id, "series": [payload["interval"]]} for run_id in payload["run_ids"]
            ]
        }

    data = ChartData(SimpleNamespace(request=request), {"p1": {"id": "run1"}, "p2": {"id": "run2"}})
    assert data.get("1min", ["p1"])["p1"]["series"] == ["1min"]
    assert data.get("1min")["p1"]["series"] == ["1min"]
    assert calls[-1]["run_ids"] == ["run2"]  # Already fetched p1 is reused.
    assert data.get("1s", ["p1"])["p1"]["series"] == ["1s"]
    assert data.get("1min", ["p1"])["p1"]["series"] == ["1min"]
    assert len(calls) == 3


def test_chart_failure_does_not_block_other_interval():
    from dashboard.chart_controls import ChartData
    from dashboard.client import APIError

    def request(method, path, payload):
        if payload["interval"] == "1s":
            raise APIError("No second data")
        return {"results": [{"id": "run1", "series": ["minute"]}]}

    data = ChartData(SimpleNamespace(request=request), {"p1": {"id": "run1"}})
    with pytest.raises(APIError):
        data.get("1s")
    assert data.get("1min")["p1"]["series"] == ["minute"]


@pytest.mark.parametrize(
    "interval", ["1s", "3s", "10s", "30s", "60s", "1min", "5min", "15min", "30min", "60min"]
)
def test_all_intervals_sample_existing_values_and_do_not_use_future(interval):
    from app.chart_sampling import SECOND_INTERVALS

    is_seconds = interval in SECOND_INTERVALS
    index = pd.date_range(
        "2024-01-03T14:00Z", periods=901 if is_seconds else 181, freq="s" if is_seconds else "min"
    )
    frame = pd.DataFrame({"AAPL": range(100, 100 + len(index)), "MSFT": 100.0}, index=index)
    result = chart_payload(frame, snapshot(), interval, index[-1].to_pydatetime())
    points = result["series"]
    assert len(points) >= 2
    assert pd.Timestamp(points[-1]["date"]) <= index[-1]
    assert all(pd.Timestamp(point["date"]) in index for point in points)
    # The sample keeps real closing observations, not averages or new prices.
    for point in result["assets"]:
        assert point["price"] == frame.loc[pd.Timestamp(point["date"]), point["symbol"]]


def test_calendar_sampling_keeps_actual_dates_missing_values_and_partial_quarter():
    from app.chart_sampling import sample_rows

    rows = [
        {"date": "2024-01-02", "portfolio": 100},
        {"date": "2024-01-31", "portfolio": None},
        {"date": "2024-02-29", "portfolio": 110},
        {"date": "2024-03-28", "portfolio": 120},
        {"date": "2024-04-05", "portfolio": 115},
    ]
    monthly = sample_rows(rows, "1mo")
    assert monthly == rows[1:]
    assert monthly[0]["portfolio"] is None
    assert sample_rows(rows, "1q") == rows[3:]


def test_second_window_is_honored_and_api_rejects_excess_history():
    from pydantic import ValidationError

    from app.dashboard_api import ChartSeriesInput

    index = pd.date_range("2024-01-03T15:00Z", periods=901, freq="s")
    frame = pd.DataFrame({"AAPL": 100.0, "MSFT": 100.0}, index=index)
    payload = chart_payload(frame, snapshot(), "3s", index[-1].to_pydatetime(), window_seconds=60)
    assert pd.Timestamp(payload["window_start"]) >= index[-1] - pd.Timedelta(seconds=60)
    with pytest.raises(ValidationError):
        ChartSeriesInput(
            run_ids=["b32d6b33-f3ad-42ee-8d24-6b423c58d499"], interval="3s", window_seconds=3600
        )


def test_chart_cache_separates_windows_and_calendar_returns_marked_series():
    from dashboard.chart_controls import ChartData

    calls = []

    def request(method, path, payload):
        calls.append(payload)
        return {"results": [{"id": "run1", "series": [payload["window_seconds"]], "assets": []}]}

    result = {
        "series": [
            {"date": "2024-01-30", "portfolio": 100},
            {"date": "2024-01-31", "portfolio": 110},
        ],
        "snapshot": {
            "symbols": ["AAPL"],
            "dates": ["2024-01-30", "2024-01-31"],
            "prices": [[100], [110]],
        },
    }
    data = ChartData(SimpleNamespace(request=request), {"p": {"id": "run1", "result": result}})
    assert data.get("3s", window_seconds=60)["p"]["series"] == [60]
    assert data.get("3s", window_seconds=900)["p"]["series"] == [900]
    assert data.get("1mo")["p"]["series"] == [result["series"][-1]]
    assert len(calls) == 3


def test_latest_session_excludes_previous_day_tail():
    index = pd.to_datetime(["2024-01-02T20:59Z", "2024-01-03T14:30Z", "2024-01-03T14:31Z"])
    frame = pd.DataFrame({"AAPL": [90.0, 100.0, 110.0], "MSFT": 100.0}, index=index)
    result = chart_payload(
        frame, snapshot(), "1min", index[-1].to_pydatetime(), window_seconds=86400
    )
    assert len(result["series"]) == 2
    assert result["series"][0]["portfolio"] == 100
    assert pd.Timestamp(result["window_start"]).date().isoformat() == "2024-01-03"
