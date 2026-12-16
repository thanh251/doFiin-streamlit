from datetime import date, timedelta

import pandas as pd
import pytest

from app.analytics.engine import transaction_values
from tests.conftest import portfolio_payload


@pytest.fixture(autouse=True)
def initial_ledger_prices(monkeypatch):
    from app.analytics.market import synthetic_prices

    monkeypatch.setattr(
        "app.ledger_runtime.alpaca_prices",
        lambda symbols, start, end, *args, **kwargs: synthetic_prices(symbols, end).loc[
            str(start) : str(end)
        ],
    )


def test_daily_paper_trades_change_cash_shares_and_growth():
    prices = pd.DataFrame(
        {"AAPL": [100, 110, 120, 130]}, index=pd.date_range("2024-01-02", periods=4, freq="B")
    )
    trades = [
        {
            "date": "2024-01-03",
            "symbol": "AAPL",
            "side": "SELL",
            "quantity": "2",
            "price": "110",
            "fee": "1",
        },
        {
            "date": "2024-01-04",
            "symbol": "AAPL",
            "side": "BUY",
            "quantity": "1",
            "price": "120",
            "fee": "1",
        },
    ]
    result = transaction_values(prices, {"AAPL": 0.5}, date(2024, 1, 2), trades, 1000)
    assert result.tolist() == pytest.approx([1, 1.049, 1.078, 1.118])
    assert result.attrs["cash"] == pytest.approx(598)
    assert result.attrs["shares"]["AAPL"] == pytest.approx(4)
    with pytest.raises(ValueError, match="Insufficient AAPL shares"):
        transaction_values(
            prices, {"AAPL": 0.5}, date(2024, 1, 2), [{**trades[0], "quantity": "6"}], 1000
        )
    with pytest.raises(ValueError, match="Insufficient USD cash"):
        transaction_values(
            prices, {"AAPL": 0.5}, date(2024, 1, 2), [{**trades[1], "quantity": "6"}], 1000
        )


def test_transactions_are_versioned_and_invalid_trade_is_rejected(client, auth, instrument_ids):
    purchase = date.today() - timedelta(days=60)
    portfolio = client.post(
        "/api/v1/portfolios",
        headers=auth,
        json={**portfolio_payload(instrument_ids), "purchase_date": purchase.isoformat()},
    ).json()
    trade = {
        "date": (purchase + timedelta(days=10)).isoformat(),
        "instrument_id": instrument_ids["AAPL"],
        "side": "SELL",
        "quantity": "0.000001",
        "price": "100",
        "fee": "0",
    }
    path = f"/api/v1/portfolios/{portfolio['id']}/transactions"
    preview = client.post(
        path + "/preview", headers=auth, json={"expected_version": 1, "transactions": [trade]}
    )
    assert preview.status_code == 200, preview.text
    assert preview.json()["shares"]["AAPL"] > 0
    assert (
        client.get(f"/api/v1/portfolios/{portfolio['id']}", headers=auth).json()["current_version"]
        == 1
    )
    saved = client.put(path, headers=auth, json={"expected_version": 1, "transactions": [trade]})
    assert saved.status_code == 200, saved.text
    assert saved.json()["current_version"] == 2
    assert saved.json()["latest_version"]["transactions"] == [trade]
    analysis = client.post(
        "/api/v1/analysis-runs",
        headers=auth,
        json={
            "portfolio_version_id": saved.json()["latest_version"]["id"],
            "source": "demo",
            "start_date": purchase.isoformat(),
            "end_date": date.today().isoformat(),
        },
    )
    assert analysis.status_code == 201, analysis.text
    assert analysis.json()["result"]["factors"][0]["weight"] > 0
    assert (
        client.get(f"/api/v1/portfolios/{portfolio['id']}/versions/1", headers=auth).json()[
            "transactions"
        ]
        == []
    )
    assert (
        client.put(path, headers=auth, json={"expected_version": 1, "transactions": []}).status_code
        == 409
    )
    invalid = {**trade, "quantity": "999999"}
    assert (
        client.put(
            path, headers=auth, json={"expected_version": 2, "transactions": [invalid]}
        ).status_code
        == 422
    )
