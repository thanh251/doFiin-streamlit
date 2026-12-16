"""Exercise the real UI against the existing FastAPI test database."""

import time
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from streamlit.testing.v1 import AppTest

from dashboard.client import APIClient, APIError

ROOT = Path(__file__).parents[1]


def bootstrap_workspace(application, extra=False):
    """Explicit test inputs, never a production auto-allocation."""
    from datetime import date, timedelta

    with TestClient(application) as client:
        ids = {i["symbol"]: i["id"] for i in client.get("/api/v1/instruments").json()}
        for name, weights in [
            ("Default", {"AAPL": ".45", "MSFT": ".35", "NVDA": ".20"}),
            ("Benchmark", {"SPY": "1"}),
            *([("Growth", {"AAPL": "1"}), ("Value", {"MSFT": "1"})] if extra else []),
        ]:
            response = client.post(
                "/api/v1/portfolios",
                json={
                    "name": name,
                    "purchase_date": (date.today() - timedelta(days=365)).isoformat(),
                    "allocations": [
                        {"instrument_id": ids[s], "weight": w} for s, w in weights.items()
                    ],
                },
            )
            assert response.status_code == 201, response.text


def test_five_tabs_analysis_backtest_research_and_context(application, monkeypatch):
    from app.dashboard_api import configure_dashboard

    configure_dashboard(application)
    from tests.test_alpaca_assets import asset, service

    catalog, _ = service(
        monkeypatch,
        [asset(s) for s in ("AAPL", "MSFT", "NVDA", "SPY", "TSLA")],
        {"AAPL", "MSFT", "NVDA", "SPY", "TSLA"},
    )
    application.state.alpaca_assets = catalog
    bootstrap_workspace(application, extra=True)
    from datetime import UTC, datetime

    from app.analytics.market import synthetic_prices

    application.state.settings.alpaca_api_key = "test-key"
    application.state.settings.alpaca_api_secret = "test-secret"

    def fixture_prices(symbols, start, end, *args, **kwargs):
        return synthetic_prices(symbols, end).loc[str(start) : str(end)]

    def fixture_loader(db, instruments, start, end, *args):
        return fixture_prices([i.symbol for i in instruments], start, end), datetime.now(UTC)

    monkeypatch.setattr("app.analytics.routes.load_prices", fixture_loader)
    monkeypatch.setattr("app.analytics.routes.alpaca_prices", fixture_prices)
    monkeypatch.setattr("app.ledger_runtime.alpaca_prices", fixture_prices)
    monkeypatch.setattr("app.analytics.research.alpaca_prices", fixture_prices)
    monkeypatch.setattr("app.analytics.research.yahoo_prices", fixture_prices)
    monkeypatch.setattr(
        application.state.dashboard_market, "snapshot", lambda symbols: ("idle", {})
    )

    import pandas as pd

    def intraday_fixture(symbols, now, **kwargs):
        index = pd.date_range(end=pd.Timestamp(now).floor("min"), periods=4, freq="min")
        return pd.DataFrame(
            {symbol: [100.0, 101.0, 99.0, 102.0] for symbol in symbols}, index=index
        )

    monkeypatch.setattr(application.state.second_prices, "get", intraday_fixture)
    monkeypatch.setattr(application.state.intraday_prices, "get", intraday_fixture)

    def local_client(self, base_url):
        self.http = TestClient(application, base_url="http://testserver/api/v1/")
        self.tokens = None
        self.expires_at = 0

    monkeypatch.setattr(APIClient, "__init__", local_client)
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=30).run()
    assert not app.exception
    assert not any(r.label == "Tài khoản" for r in app.radio)
    assert not any(b.label in {"Tiếp tục", "Đăng xuất", "Đăng nhập"} for b in app.button)
    assert not app.error, [e.value for e in app.error]
    assert [tab.label for tab in app.tabs] == [
        "Danh mục",
        "Rủi ro",
        "Tín hiệu",
        "Kiểm thử",
        "Yếu tố",
    ]
    assert not any(b.label == "Chạy phân tích" for b in app.button)
    assert not app.exception
    assert not app.error, [e.value for e in app.error]
    assert not app.session_state["analysis"]["result"]["metadata"]["is_demo"]
    assert app.session_state["analysis"]["parameters"]["source"] == "alpaca"
    assert len(app.metric) >= 10
    selector = next(m for m in app.multiselect if m.label == "Danh mục so sánh")
    assert len(selector.value) == 2
    assert len(selector.options) == 3
    original_selection = list(selector.value)
    with TestClient(application) as client:
        all_profiles = client.get("/api/v1/portfolios").json()
    benchmark_id = app.session_state["benchmark-profile"]
    all_comparisons = [p["id"] for p in all_profiles if p["id"] != benchmark_id]
    selector.set_value(all_comparisons).run()
    assert not app.exception
    assert not app.error
    assert len(app.session_state["comparison-profiles"]) == 3
    next(m for m in app.multiselect if m.label == "Danh mục so sánh").set_value(
        original_selection
    ).run()
    assert len(app.session_state["comparison-profiles"]) == 2
    baseline = app.session_state["analysis"]["id"]
    assert not any(s.label == "Độ chi tiết biểu đồ" for s in app.selectbox)
    modes = {
        "comparison-growth": "1d",
        "growth": "1d",
        "asset-price": "1min",
        "comparison-risk": "1d",
        "drawdown": "1d",
    }
    for key, interval in [
        ("comparison-growth", "1min"),
        ("asset-price", "1s"),
        ("growth", "1min"),
        ("drawdown", "1s"),
        ("comparison-risk", "1min"),
    ]:
        selector = next(s for s in app.selectbox if s.key == f"chart-interval:{key}")
        selector.set_value(interval).run()
        modes[key] = interval
        assert not app.exception
        assert not app.error, [e.value for e in app.error]
        assert app.session_state["analysis"]["id"] == baseline
        for chart_key, expected in modes.items():
            actual = next(s for s in app.selectbox if s.key == f"chart-interval:{chart_key}")
            assert actual.value == expected
        assert any(s.label == "Tài sản xem giá" for s in app.selectbox)

    next(b for b in app.button if b.label == "Chạy kiểm thử").click().run()
    assert not app.exception
    assert not app.error, [e.value for e in app.error]
    assert app.session_state["backtest_result"]["result"]["series"]
    assert not any(b.label == "Tải phân tích yếu tố mở rộng" for b in app.button)
    assert not app.exception
    assert not app.error, [e.value for e in app.error]
    assert app.session_state["research"]["factors"]
    next(b for b in app.button if b.label == "Tính phương án phân bổ").click().run()
    assert not app.exception
    assert not app.error, [e.value for e in app.error]
    assert app.session_state["optimization"]["weights"]
    # Create a second model, compare both automatically, and edit a version.
    current = app.session_state["analysis"]["portfolio_version_id"]
    with TestClient(application) as client:
        profiles = client.get("/api/v1/portfolios").json()
        details = [client.get(f"/api/v1/portfolios/{p['id']}").json() for p in profiles]
    detail = next(d for d in details if d["latest_version"]["id"] == current)
    next(m for m in app.multiselect if m.label == "Tài sản trong danh mục").set_value(
        [a["instrument_id"] for a in detail["latest_version"]["allocations"]]
    ).run()
    next(b for b in app.button if b.label == "Tạo danh mục mới").click().run()
    assert not app.exception
    assert not app.error, [e.value for e in app.error]
    assert len(app.multiselect[0].value) == 2
    assert len(app.session_state["analysis_cache"]) >= 2
    old_id = app.session_state["analysis"]["portfolio_version_id"]
    next(b for b in app.button if b.label == "Lưu phiên bản mới").click().run()
    assert not app.exception
    assert not app.error, [e.value for e in app.error]
    assert app.session_state["analysis"]["portfolio_version_id"] != old_id
    assert len(app.metric) >= 10
    # Record an actual execution in the UI, preserving the prior portfolio version.
    next(r for r in app.radio if r.label == "Loại giao dịch").set_value("SELL")
    next(t for t in app.text_input if t.label == "Số lượng khớp").set_value("0.000001")
    next(t for t in app.text_input if t.label == "Giá khớp thực tế (USD)").set_value("100")
    next(b for b in app.button if b.label == "Ghi giao dịch").click().run()
    assert not app.exception
    assert not app.error, [e.value for e in app.error]
    assert app.session_state["analysis"]["result"]["ledger"] is not None
    with TestClient(application) as client:
        detail = client.get(f"/api/v1/portfolios/{detail['id']}").json()
    assert detail["latest_version"]["transactions"][-1]["side"] == "SELL"


def test_client_refresh_and_error_mapping(client):
    from tests.conftest import register_login

    api = APIClient("http://unused")
    api.http.close()
    api.http = client
    tokens = register_login(client)
    api._token(tokens)
    api.expires_at = time.monotonic() - 1
    # TestClient defaults to the API root, so provide the API prefix for this case.
    api.http.base_url = "http://testserver/api/v1/"
    assert api.request("GET", "users/me")["email"] == "alice@example.com"
    assert api.tokens["refresh_token"] != tokens["refresh_token"]
    with pytest.raises(APIError, match="Not Found"):
        api.request("GET", "missing-resource")


def test_connection_error_is_actionable():
    api = APIClient("http://unused")
    api.http.close()

    def unavailable(request):
        raise httpx.ConnectError("offline")

    api.http = httpx.Client(transport=httpx.MockTransport(unavailable), base_url="http://unused/")
    with pytest.raises(APIError, match="FastAPI"):
        api.request("GET", "portfolios")
    api.close()


def test_api_only_routes_and_alpaca_source(application, monkeypatch):
    from app import dashboard_api

    monkeypatch.setattr(dashboard_api, "get_settings", lambda: application.state.settings)
    api_app = dashboard_api.create_app()
    with TestClient(api_app) as client:
        assert client.get("/ready").status_code == 200
        assert client.get("/api/v1/dashboard/config").json()["sources"] == ["alpaca"]
        assert client.get("/").status_code == 404
        assert client.post("/api/v1/auth/register").status_code == 404
        profiles = client.get("/api/v1/portfolios").json()
        assert profiles == []
        with TestClient(api_app) as second_client:
            assert second_client.get("/api/v1/portfolios").json() == profiles
        assert client.get("/api/v1/layouts/risk").status_code == 404
        assert client.get("/api/v1/subscription").status_code == 404


def test_shared_dashboard_refused_in_production(application, monkeypatch):
    from app import dashboard_api

    settings = application.state.settings.model_copy(update={"app_env": "production"})
    monkeypatch.setattr(dashboard_api, "get_settings", lambda: settings)
    with pytest.raises(ValueError, match="production"):
        dashboard_api.create_app()


def test_end_weights_include_price_drift_and_uninvested_cash():
    import numpy as np
    import pandas as pd

    from app.analytics.engine import build_analysis

    days = pd.bdate_range("2024-01-01", periods=100)
    prices = pd.DataFrame(
        {
            "AAPL": np.linspace(100, 200, 100),
            "MSFT": np.full(100, 100),
            "SPY": np.linspace(100, 110, 100),
        },
        index=days,
    )
    # At the end AAPL is worth 1.0, MSFT .25, cash .25 per initial dollar.
    result = build_analysis(prices, {"AAPL": 0.5, "MSFT": 0.25}, "SPY", days[0].date())
    weights = {row["symbol"]: row["weight"] for row in result["factors"]}
    assert weights["AAPL"] == pytest.approx(2 / 3)
    assert weights["MSFT"] == pytest.approx(1 / 6)
    assert 1 - sum(weights.values()) == pytest.approx(1 / 6)


def test_dashboard_rejects_demo_and_does_not_fallback(application, monkeypatch):
    from datetime import date, timedelta

    from app.dashboard_api import configure_dashboard

    configure_dashboard(application)
    bootstrap_workspace(application)

    def unavailable(*args, **kwargs):
        raise ValueError("Alpaca từ chối API key hoặc quyền truy cập IEX (HTTP 401).")

    monkeypatch.setattr("app.analytics.routes.load_prices", unavailable)
    with TestClient(application) as client:
        profiles = client.get("/api/v1/portfolios").json()
        detail = client.get(f"/api/v1/portfolios/{profiles[0]['id']}").json()
        payload = dict(
            portfolio_version_id=detail["latest_version"]["id"],
            benchmark_portfolio_id=profiles[1]["id"],
            start_date=(date.today() - timedelta(days=90)).isoformat(),
            end_date=date.today().isoformat(),
        )
        for source in ("demo", "yahoo"):
            rejected = client.post("/api/v1/analysis-runs", json=dict(payload, source=source))
            assert rejected.status_code == 422
            assert rejected.json()["error"]["code"] == "SOURCE_NOT_ALLOWED"
        failed = client.post("/api/v1/analysis-runs", json=dict(payload, source="alpaca"))
        assert failed.status_code == 422
        assert "401" in failed.json()["error"]["message"]
        history = client.get(f"/api/v1/portfolios/{profiles[0]['id']}/analysis-history").json()
        assert history == []


def test_new_workspace_searches_alpaca_without_seed_allocations(application, monkeypatch):
    from datetime import UTC, datetime

    from app.dashboard_api import configure_dashboard
    from tests.test_alpaca_assets import asset, service

    configure_dashboard(application)
    catalog, _ = service(
        monkeypatch, [asset("TSLA", name="Provider supplied company name")], {"TSLA"}
    )
    application.state.alpaca_assets = catalog
    now = datetime.now(UTC)
    monkeypatch.setattr(
        application.state.dashboard_market,
        "snapshot",
        lambda symbols: ("live", {"TSLA": (321.45, now)}),
    )

    def local_client(self, base_url):
        self.http = TestClient(application, base_url="http://testserver/api/v1/")
        self.tokens, self.expires_at = None, 0

    monkeypatch.setattr(APIClient, "__init__", local_client)
    app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=30).run()
    assert not app.exception
    next(r for r in app.radio if r.label == "Khởi tạo danh mục").set_value("Phân bổ mô hình").run()
    assert len(app.multiselect[0].options) == 0
    assert not app.metric
    next(t for t in app.text_input if t.label == "Tìm mã hoặc tên tài sản trên Alpaca").set_value(
        "TSLA"
    ).run()
    assert not app.exception
    assert any("Provider supplied company name" in option for option in app.multiselect[0].options)
    instrument_id = next(iter(app.session_state["asset_catalog"]))
    app.multiselect[0].set_value([instrument_id]).run()
    assert not app.exception
    assert any(
        "Giá giao dịch (USD)" in df.value.columns
        and 321.45 in df.value["Giá giao dịch (USD)"].values
        for df in app.dataframe
    )
    with TestClient(application) as client:
        assert client.get("/api/v1/portfolios").json() == []
        quote = client.post(
            "/api/v1/dashboard/asset-quotes", json={"instrument_ids": [instrument_id]}
        )
        assert quote.status_code == 200
        item = quote.json()["items"][0]
        assert item["name"] == "Provider supplied company name"
        assert item["price"] == 321.45
        assert item["as_of"] == now.isoformat()
        assert not item["stale"]
        catalog.request = lambda *args: (_ for _ in ()).throw(RuntimeError("unused cache"))
        monkeypatch.setattr(
            application.state.dashboard_market, "snapshot", lambda symbols: ("idle", {})
        )
        missing = client.post(
            "/api/v1/dashboard/asset-quotes", json={"instrument_ids": [instrument_id]}
        )
        assert missing.json()["items"][0]["price"] is None
        assert missing.json()["items"][0]["stale"]

        created = client.post(
            "/api/v1/portfolios",
            json={
                "name": "Provider selected portfolio",
                "allocations": [{"instrument_id": instrument_id, "weight": "1"}],
            },
        )
        assert created.status_code == 201
        assert created.json()["latest_version"]["allocations"][0]["symbol"] == "TSLA"
        assert len(client.get("/api/v1/portfolios").json()) == 1
