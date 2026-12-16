"""Cash and weighted-average cost accounting for user-recorded executions (no broker orders)."""

from copy import deepcopy
from datetime import UTC, datetime, time
from decimal import Decimal
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd

NY = ZoneInfo("America/New_York")
D = Decimal


def event_time(trade):
    if trade.get("executed_at"):
        value = datetime.fromisoformat(str(trade["executed_at"]).replace("Z", "+00:00"))
        if value.tzinfo is None:
            raise ValueError("Thời điểm giao dịch phải có múi giờ.")
        return value.astimezone(UTC)
    # Legacy date-only records have no intraday execution time: use session close explicitly.
    return datetime.combine(datetime.fromisoformat(trade["date"]).date(), time(16), NY).astimezone(
        UTC
    )


def initial_model(prices, weights, start, capital, transactions):
    positive = {s: w for s, w in weights.items() if w > 0}
    eligible = prices
    if positive:
        eligible = prices.loc[prices.index >= pd.Timestamp(start)].dropna(subset=list(positive))
    if positive and eligible.empty:
        raise ValueError("Chưa có giá Alpaca từ ngày khởi tạo danh mục.")
    capital = D(str(capital))
    positions = {}
    for symbol, weight in positive.items():
        cost = capital * D(str(weight))
        price = D(str(eligible.iloc[0][symbol]))
        positions[symbol] = {
            "quantity": str(cost / price),
            "cost_basis": str(cost),
            "realized": "0",
        }
    model = {
        "initial_cash": str(capital * (1 - sum(D(str(w)) for w in weights.values()))),
        "initial_positions": positions,
        "transactions": transactions,
        "capital": str(capital),
        "start_date": str(start),
    }
    return model


def initial_state(model):
    return {
        "cash": D(model["initial_cash"]),
        "positions": {
            s: {key: D(value) for key, value in row.items()}
            for s, row in model["initial_positions"].items()
        },
        "fees": D("0"),
    }


def apply_trade(state, trade):
    symbol = trade["symbol"]
    q, price, fee = (D(str(trade[key])) for key in ("quantity", "price", "fee"))
    if not all(value.is_finite() for value in (q, price, fee)) or q <= 0 or price <= 0 or fee < 0:
        raise ValueError("Số lượng, giá và phí giao dịch không hợp lệ.")
    row = state["positions"].setdefault(
        symbol, {"quantity": D("0"), "cost_basis": D("0"), "realized": D("0")}
    )
    if trade["side"] == "BUY":
        total = q * price + fee
        if total > state["cash"]:
            raise ValueError(f"Insufficient USD cash: không đủ tiền mặt để mua {symbol}.")
        state["cash"] -= total
        row["quantity"] += q
        row["cost_basis"] += total
    elif trade["side"] == "SELL":
        if q > row["quantity"]:
            raise ValueError(f"Insufficient {symbol} shares: không đủ số lượng để bán.")
        proceeds = q * price - fee
        if state["cash"] + proceeds < 0:
            raise ValueError("Phí bán vượt số tiền mặt khả dụng.")
        cost = row["cost_basis"] * q / row["quantity"]
        row["quantity"] -= q
        row["cost_basis"] -= cost
        row["realized"] += proceeds - cost
        state["cash"] += proceeds
    else:
        raise ValueError("Chỉ chấp nhận giao dịch BUY hoặc SELL.")
    state["fees"] += fee


def ordered_trades(model):
    return [
        trade
        for _, trade in sorted(
            enumerate(model["transactions"]), key=lambda item: (event_time(item[1]), item[0])
        )
    ]


def replay(model, as_of=None):
    state = initial_state(model)
    for trade in ordered_trades(model):
        if as_of is None or event_time(trade) <= as_of:
            apply_trade(state, trade)
    return state


def state_value(state, prices):
    total = float(state["cash"])
    for symbol, row in state["positions"].items():
        if row["quantity"] == 0:
            continue
        price = prices.get(symbol)
        if price is None or not np.isfinite(float(price)):
            return float("nan")
        total += float(row["quantity"]) * float(price)
    return total


def value_model(prices, model, daily=False, now=None):
    now = now or datetime.now(UTC)
    state, events = initial_state(model), ordered_trades(model)
    cursor, values, states = 0, [], []
    for timestamp, row in prices.iterrows():
        if daily:
            cutoff = datetime.combine(timestamp.date(), time(16), NY).astimezone(UTC)
            if timestamp.date() == now.astimezone(NY).date():
                cutoff = now
        else:
            cutoff = timestamp.to_pydatetime()
        while cursor < len(events) and event_time(events[cursor]) <= cutoff:
            apply_trade(state, events[cursor])
            cursor += 1
        values.append(state_value(state, row.to_dict()))
        states.append(deepcopy(state))
    return pd.Series(values, index=prices.index, dtype=float), states


def summary(model, prices, as_of=None):
    state = replay(model, as_of)
    total = state_value(state, prices)
    rows = []
    for symbol, row in state["positions"].items():
        quantity, basis = float(row["quantity"]), float(row["cost_basis"])
        price = prices.get(symbol)
        value = (
            0.0
            if quantity == 0
            else quantity * float(price)
            if price is not None and np.isfinite(float(price))
            else None
        )
        rows.append(
            {
                "symbol": symbol,
                "quantity": quantity,
                "average_cost": basis / quantity if quantity else None,
                "cost_basis": basis,
                "price": float(price) if price is not None and np.isfinite(float(price)) else None,
                "market_value": value,
                "realized_pnl": float(row["realized"]),
                "unrealized_pnl": value - basis if value is not None else None,
                "weight": value / total
                if value is not None and np.isfinite(total) and total > 0
                else None,
            }
        )
    return {
        "cash": float(state["cash"]),
        "portfolio_value": total if np.isfinite(total) else None,
        "positions": rows,
        "realized_pnl": sum(float(r["realized"]) for r in state["positions"].values()),
        "unrealized_pnl": sum(r["unrealized_pnl"] or 0 for r in rows)
        if np.isfinite(total)
        else None,
        "total_fees": float(state["fees"]),
        "method": "Giá vốn bình quân gia quyền, bao gồm phí mua.",
    }
