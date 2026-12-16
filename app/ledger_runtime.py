"""Resolve persisted execution journals to a book, independently from historical analytics."""

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from threading import Lock

import pandas as pd
from sqlalchemy import select

from app.analytics.market import alpaca_prices
from app.ledger import initial_model, replay, summary
from app.models import Instrument, PortfolioAllocation


def version_instruments(db, version):
    allocations = list(
        db.scalars(
            select(PortfolioAllocation).where(
                PortfolioAllocation.portfolio_version_id == version.id
            )
        )
    )
    ids = {row.instrument_id for row in allocations}
    ids.update(trade["instrument_id"] for trade in version.transactions or [])
    # JSON transaction IDs are strings, database IDs are UUIDs.
    from uuid import UUID

    ids = {UUID(str(i)) for i in ids}
    instruments = {i.id: i for i in db.scalars(select(Instrument).where(Instrument.id.in_(ids)))}
    return allocations, instruments


def model_for_version(request, db, version):
    if not version.purchase_date:
        raise ValueError("Cần đặt ngày khởi tạo trước khi ghi mua/bán.")
    allocations, instruments = version_instruments(db, version)
    weights = {instruments[a.instrument_id].symbol: float(a.weight) for a in allocations}
    key = (
        str(version.portfolio_id),
        str(version.purchase_date),
        str(version.initial_capital),
        tuple(sorted((str(a.instrument_id), str(a.weight)) for a in allocations)),
    )
    state = request.app.state
    if not hasattr(state, "ledger_models"):
        state.ledger_models, state.ledger_models_lock = {}, Lock()
    with state.ledger_models_lock:
        if key not in state.ledger_models:
            if weights:
                prices = alpaca_prices(
                    list(weights),
                    version.purchase_date,
                    min(datetime.now(UTC).date(), version.purchase_date + timedelta(days=14)),
                    state.settings,
                    adjustment="raw",
                )
            else:
                prices = pd.DataFrame(index=pd.DatetimeIndex([version.purchase_date]))
            model = initial_model(
                prices, weights, version.purchase_date, version.initial_capital, []
            )
            if len(state.ledger_models) >= 128:
                state.ledger_models.pop(next(iter(state.ledger_models)))
            state.ledger_models[key] = model
        model = deepcopy(state.ledger_models[key])
    model["transactions"] = version.transactions or []
    return model, allocations, instruments


def book_output(request, model, instruments):
    now = datetime.now(UTC)
    state = replay(model, now)
    held = {s for s, row in state["positions"].items() if row["quantity"] > 0}
    quotes, warnings = {}, []
    market = getattr(request.app.state, "dashboard_market", None)
    if held and market:
        try:
            _, quotes = market.snapshot(held)
        except ValueError as error:
            warnings.append(str(error))
    book = summary(model, {s: q[0] for s, q in quotes.items() if q}, now)
    book["shares"] = {s: float(row["quantity"]) for s, row in state["positions"].items()}
    book["as_of"] = min((q[1] for q in quotes.values() if q), default=now).isoformat()
    book["checked_at"], book["warnings"] = now.isoformat(), warnings
    book["stale"] = any(
        not quotes.get(s) or (now - quotes[s][1]).total_seconds() > 120 for s in held
    )
    book["instruments"] = [
        {"id": str(i.id), "symbol": i.symbol, "name": i.name} for i in instruments.values()
    ]
    book["legacy_time_assumption"] = any(not t.get("executed_at") for t in model["transactions"])
    return book
