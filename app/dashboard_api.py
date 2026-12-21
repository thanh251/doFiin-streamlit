"""API-only entry point for the fixed Streamlit dashboard."""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Literal
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field, model_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.alpaca_assets import CatalogUnavailable
from app.analytics.routes import owned_analysis
from app.chart_sampling import HISTORY_INTERVALS, SECOND_INTERVALS
from app.config import get_settings
from app.dashboard_charts import SecondPrices, chart_payload, historical_payload
from app.dashboard_market import DashboardMarket, mark_analysis
from app.dependencies import DB, CurrentIdentity, get_identity
from app.errors import fail
from app.main import create_app as original_app
from app.models import Instrument, User


class LiveComparisonInput(BaseModel):
    run_ids: list[UUID] = Field(min_length=1)


class ChartSeriesInput(LiveComparisonInput):
    interval: Literal[
        "1s",
        "3s",
        "10s",
        "30s",
        "60s",
        "1min",
        "5min",
        "15min",
        "30min",
        "60min",
        "1d",
        "1mo",
        "1q",
    ]
    window_seconds: int | None = Field(default=None, ge=60, le=86400)

    @model_validator(mode="after")
    def validate_window(self):
        if self.interval in SECOND_INTERVALS and (self.window_seconds or 900) > 900:
            raise ValueError("Biểu đồ theo giây hỗ trợ tối đa 15 phút.")
        return self


class AssetQuoteInput(BaseModel):
    instrument_ids: list[UUID] = Field(min_length=1, max_length=12)


def create_app():
    settings = get_settings()
    app = original_app(settings, serve_web=False)
    configure_dashboard(app)
    return app


def configure_dashboard(app):
    app.state.auto_create_profiles = False
    app.state.allowed_analysis_sources = {"alpaca"}
    if app.state.settings.app_env == "production":
        raise ValueError("The shared dashboard workspace is local-only, not for production.")
    workspace_lock = Lock()
    app.state.dashboard_market = DashboardMarket(app.state.settings, app.state.alpaca_live)
    app.state.second_prices = SecondPrices(app.state.settings, app.state.alpaca_live)

    @dataclass
    class WorkspaceIdentity:
        user: User

    def workspace_identity(db: DB):
        # One persistent local workspace, separate from previously registered accounts.
        with workspace_lock:
            email = "local-dashboard@dofiin.invalid"
            user = db.scalar(select(User).where(User.email == email))
            if user is None:
                user = User(email=email, display_name="Danh mục local", password_hash=None)
                db.add(user)
                try:
                    db.flush()
                    db.commit()
                except IntegrityError:
                    db.rollback()
                    user = db.scalar(select(User).where(User.email == email))
                    if user is None:
                        raise
            return WorkspaceIdentity(user=user)

    app.dependency_overrides[get_identity] = workspace_identity

    @app.post("/api/v1/dashboard/chart-series", tags=["Dashboard"])
    def chart_series(data: ChartSeriesInput, identity: CurrentIdentity, db: DB):
        runs = [owned_analysis(db, run_id, identity.user.id) for run_id in data.run_ids]
        if any(run.parameters.get("source") != "alpaca" for run in runs):
            fail(422, "SOURCE_NOT_ALLOWED", "Biểu đồ chỉ sử dụng dữ liệu Alpaca IEX.")
        if data.interval in HISTORY_INTERVALS:
            return {
                "interval": data.interval,
                "results": [
                    {"id": str(run.id), **historical_payload(run.result, data.interval)}
                    for run in runs
                ],
            }
        now = datetime.now(UTC)
        end_day = min(run.parameters["end_date"] for run in runs)
        boundary = datetime.fromisoformat(end_day).replace(
            tzinfo=ZoneInfo("America/New_York")
        ) + timedelta(days=1)
        end = min(now, boundary.astimezone(UTC) - timedelta(microseconds=1))
        symbols = sorted({s for run in runs for s in run.result["snapshot"]["base_prices"]})
        if not symbols:
            fail(
                422,
                "CHART_DATA_UNAVAILABLE",
                "Danh mục chỉ có tiền mặt, chưa có chuỗi giá tài sản.",
            )
        try:
            frame = (
                app.state.second_prices.get(symbols, end)
                if data.interval in SECOND_INTERVALS
                else app.state.intraday_prices.get(symbols, end, adjustment="raw")
            )
            return {
                "interval": data.interval,
                "results": [
                    {
                        "id": str(run.id),
                        **chart_payload(
                            frame,
                            run.result["snapshot"],
                            data.interval,
                            end,
                            raw_prices=True,
                            window_seconds=data.window_seconds,
                        ),
                    }
                    for run in runs
                ],
            }
        except ValueError as error:
            fail(422, "CHART_DATA_UNAVAILABLE", str(error))

    @app.post("/api/v1/dashboard/asset-quotes", tags=["Dashboard"])
    def asset_quotes(data: AssetQuoteInput, identity: CurrentIdentity, db: DB):
        instruments = list(
            db.scalars(
                select(Instrument).where(
                    Instrument.id.in_(data.instrument_ids), Instrument.is_active.is_(True)
                )
            )
        )
        if {i.id for i in instruments} != set(data.instrument_ids):
            fail(422, "INVALID_INSTRUMENT", "Tài sản không hợp lệ hoặc không còn hoạt động.")
        symbols = {i.symbol for i in instruments}
        try:
            catalog = app.state.alpaca_assets.assets()
            supported = app.state.alpaca_assets.supported(symbols)
            if symbols - supported:
                fail(
                    422,
                    "UNSUPPORTED_ALPACA_ASSET",
                    "Alpaca chưa xác nhận dữ liệu IEX: " + ", ".join(sorted(symbols - supported)),
                )
            status, quotes = app.state.dashboard_market.snapshot(symbols)
        except (CatalogUnavailable, ValueError) as error:
            fail(502, "ALPACA_UNAVAILABLE", str(error))
        now = datetime.now(UTC)
        return {
            "source": "alpaca",
            "feed": "iex",
            "checked_at": now.isoformat(),
            "stream_status": status,
            "items": [
                {
                    "id": str(i.id),
                    "symbol": i.symbol,
                    "name": catalog[i.symbol].get("name"),
                    "exchange": catalog[i.symbol].get("exchange"),
                    "asset_class": catalog[i.symbol].get("class"),
                    "price": quotes[i.symbol][0] if quotes.get(i.symbol) else None,
                    "as_of": quotes[i.symbol][1].isoformat() if quotes.get(i.symbol) else None,
                    "stale": not quotes.get(i.symbol)
                    or (now - quotes[i.symbol][1]).total_seconds() > 120,
                }
                for i in sorted(instruments, key=lambda item: item.symbol)
            ],
        }

    @app.post("/api/v1/dashboard/live", tags=["Dashboard"])
    def live_comparison(data: LiveComparisonInput, identity: CurrentIdentity, db: DB):
        runs = [owned_analysis(db, run_id, identity.user.id) for run_id in data.run_ids]
        if any(run.parameters.get("source") != "alpaca" for run in runs):
            fail(422, "SOURCE_NOT_ALLOWED", "Dashboard chỉ sử dụng giá thật từ Alpaca IEX.")
        now = datetime.now(UTC)
        symbols = set()
        eligible = set()
        for run in runs:
            if (
                run.parameters.get("source") == "alpaca"
                and run.parameters["end_date"]
                >= now.astimezone(ZoneInfo("America/New_York")).date().isoformat()
            ):
                eligible.add(run.id)
                symbols.update(
                    run.result["snapshot"].get(
                        "active_symbols", run.result["snapshot"].get("live_reference", {})
                    )
                )
        stream_status, quotes = "historical", {}
        warnings = []
        if symbols:
            try:
                stream_status, quotes = app.state.dashboard_market.snapshot(symbols)
            except ValueError as error:
                warnings.append(str(error))
        outputs = []
        for run in runs:
            result, marked = mark_analysis(run, quotes if run.id in eligible else {}, now)
            outputs.append({"id": str(run.id), "result": result, "marked": marked})
        return {
            "checked_at": now.isoformat(),
            "stream_status": stream_status,
            "results": outputs,
            "warnings": warnings,
            "quotes": [
                {
                    "symbol": s,
                    "price": q[0],
                    "as_of": q[1].isoformat(),
                    "age_seconds": max(0, (now - q[1]).total_seconds()),
                }
                for s, q in sorted(quotes.items())
                if q
            ],
        }

    @app.get("/api/v1/dashboard/config", tags=["Dashboard"])
    def dashboard_config():
        return {
            "alpaca_configured": bool(
                app.state.settings.alpaca_api_key and app.state.settings.alpaca_api_secret
            ),
            "currency": "USD",
            "market": "US equities",
            "sources": ["alpaca"],
        }
