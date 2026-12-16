"""Shared last-trade cache and live valuation of portfolio holdings."""

from copy import deepcopy
from datetime import datetime
from threading import Lock
from time import monotonic
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from app.analytics.engine import TRADING_DAYS, finite, performance
from app.ledger import replay, state_value, summary

NY = ZoneInfo("America/New_York")


class DashboardMarket:
    def __init__(self, settings, stream):
        self.settings, self.stream = settings, stream
        self.lock = Lock()
        self.quotes, self.fetched = {}, {}

    def snapshot(self, symbols):
        self.stream.subscribe(symbols)
        stream_status, streamed = self.stream.snapshot(symbols)
        with self.lock:
            missing = [s for s in symbols if monotonic() - self.fetched.get(s, -1e9) > 30]
            if missing:
                try:
                    response = requests.get(
                        "https://data.alpaca.markets/v2/stocks/trades/latest",
                        params={"symbols": ",".join(sorted(missing)), "feed": "iex"},
                        headers={
                            "APCA-API-KEY-ID": self.settings.alpaca_api_key,
                            "APCA-API-SECRET-KEY": self.settings.alpaca_api_secret,
                        },
                        timeout=10,
                    )
                    response.raise_for_status()
                    payload = response.json()
                    for symbol in missing:
                        trade = payload.get("trades", {}).get(symbol)
                        if trade and np.isfinite(float(trade["p"])) and float(trade["p"]) > 0:
                            self.quotes[symbol] = (
                                float(trade["p"]),
                                datetime.fromisoformat(trade["t"].replace("Z", "+00:00")),
                            )
                        self.fetched[symbol] = monotonic()
                except (requests.RequestException, ValueError, KeyError, TypeError):
                    # A disconnected stream must not relabel old quotes as current.
                    if not all(streamed.get(s) for s in missing):
                        raise ValueError(
                            "Không lấy được giao dịch mới nhất từ Alpaca IEX."
                        ) from None
            for symbol, quote in streamed.items():
                if quote and (symbol not in self.quotes or quote[1] > self.quotes[symbol][1]):
                    self.quotes[symbol] = quote
            quotes = {s: self.quotes.get(s) for s in symbols}
        return stream_status, quotes


def mark_analysis(run, quotes, now):
    """Replace today's provisional daily point, never add one observation per polling tick."""
    result = deepcopy({k: v for k, v in run.result.items() if k not in {"snapshot", "paper"}})
    reference = run.result["snapshot"].get("live_reference", {})
    snapshot = run.result["snapshot"]
    model, bmodel = snapshot.get("ledger_model"), snapshot.get("benchmark_ledger_model")
    relevant = set(reference) | set(snapshot["symbols"]) | set(snapshot["benchmark_weights"])
    for book in (model, bmodel):
        if book:
            relevant.update(book["initial_positions"])
            relevant.update(t["symbol"] for t in book["transactions"])
    today = now.astimezone(NY).date().isoformat()
    usable = {
        s: q
        for s, q in quotes.items()
        if q
        and s in relevant
        and (model or s in reference)
        and np.isfinite(q[0])
        and q[0] > 0
        and q[1].astimezone(NY).date().isoformat() == today
        and -5 <= (now - q[1]).total_seconds() <= 120
    }
    if not usable or run.parameters["end_date"] < today:
        return result, False
    snapshot = run.result["snapshot"]
    prices = {}
    for symbol, ref in reference.items():
        raw = usable[symbol][0] if symbol in usable else ref["last_raw"]
        prices[symbol] = ref["last_adjusted"] * raw / ref["last_raw"]

    if model:
        # Execution quantities use raw prices; a first daily bar is not required.
        prices.update(
            {
                s: p
                for s, p in snapshot.get("last_prices", {}).items()
                if p is not None and np.isfinite(p) and p > 0
            }
        )
        prices.update({s: q[0] for s, q in usable.items()})
        held = {
            s
            for book in (model, bmodel)
            if book
            for s, row in replay(book, now)["positions"].items()
            if row["quantity"] > 0
        }
        missing = held - prices.keys()
        if missing:
            result["metadata"]["partial_quotes"] = True
            result["metadata"].setdefault("warnings", []).append(
                "Chưa đủ giá để định giá live: " + ", ".join(sorted(missing))
            )
            return result, False

    def index(weights, model=None):
        if model:
            return 100 * state_value(replay(model, now), prices) / model["period_base_value"]
        return 100 * (
            max(0, 1 - sum(weights.values()))
            + sum(weight * prices[s] / reference[s]["base"] for s, weight in weights.items())
        )

    weights = dict(zip(snapshot["symbols"], snapshot["weights"], strict=True))
    p, b = index(weights, model), index(snapshot["benchmark_weights"], bmodel)
    if model:
        result["ledger"] = summary(model, prices, now)
        weights = {r["symbol"]: r["weight"] or 0 for r in result["ledger"]["positions"]}
    rows = result["series"]
    row = dict(rows[-1], date=today, portfolio=p, benchmark=b)
    if rows[-1]["date"] == today:
        rows[-1] = row
    else:
        rows.append(row)
    frame = pd.DataFrame(rows)
    pg, bg = frame.portfolio / 100, frame.benchmark / 100
    daily, bdaily = pg.pct_change().iloc[1:], bg.pct_change().iloc[1:]
    if model:
        daily, bdaily = pg.pct_change(), bg.pct_change()
        daily.iloc[0], bdaily.iloc[0] = pg.iloc[0] - 1, bg.iloc[0] - 1
    metrics = performance(pg, daily, run.parameters["risk_free_rate"])
    if model and len(daily) < 2:
        metrics.update(annualized_return=None, annualized_volatility=None, sharpe_ratio=None)
    variance = bdaily.var()
    beta = finite(daily.cov(bdaily) / variance) if variance > 1e-15 else None
    rf = (1 + run.parameters["risk_free_rate"]) ** (1 / TRADING_DAYS) - 1
    metrics.update(
        benchmark_return=finite(bg.iloc[-1] - 1),
        excess_return=finite(pg.iloc[-1] - bg.iloc[-1]),
        beta=beta,
        capm_alpha=finite(((daily.mean() - rf) - beta * (bdaily.mean() - rf)) * TRADING_DAYS)
        if beta is not None
        else None,
    )
    result["metrics"] = metrics
    rows[-1].update(
        drawdown=finite(pg.iloc[-1] / pg.cummax().clip(lower=1).iloc[-1] - 1),
        benchmark_drawdown=finite(bg.iloc[-1] / bg.cummax().clip(lower=1).iloc[-1] - 1),
        volatility=finite(daily.tail(20).std() * np.sqrt(TRADING_DAYS))
        if len(daily) >= 20
        else None,
        benchmark_volatility=finite(bdaily.tail(20).std() * np.sqrt(TRADING_DAYS))
        if len(bdaily) >= 20
        else None,
        rolling_beta=finite(daily.tail(20).cov(bdaily.tail(20)) / bdaily.tail(20).var())
        if len(bdaily) >= 20 and bdaily.tail(20).var() > 1e-15
        else None,
    )
    signal_growth = list(snapshot.get("signal_growth", frame.portfolio.tolist()))
    signal_dates = snapshot.get("signal_dates", snapshot["dates"])
    if signal_dates[-1] == today:
        signal_growth[-1] = p
    else:
        signal_growth.append(p)
    for field, window in [
        ("ma_short", run.parameters["short_window"]),
        ("ma_long", run.parameters["long_window"]),
    ]:
        rows[-1][field] = (
            finite(np.mean(np.asarray(signal_growth[-window:], dtype=float)))
            if len(signal_growth) >= window
            else None
        )
    short, long = rows[-1]["ma_short"], rows[-1]["ma_long"]
    if short is not None and long is not None:
        result["signals"]["current"] = (
            "BULLISH" if short > long * 1.005 else "BEARISH" if short < long * 0.995 else "NEUTRAL"
        )
    asset_daily = {}
    for factor in result["factors"]:
        symbol = factor["symbol"]
        if model:
            factor["weight"] = weights.get(symbol, 0)
        if symbol not in prices or symbol not in reference:
            continue
        ratio = prices[symbol] / reference[symbol]["base"]
        factor["period_return"] = ratio - 1
        factor["weight"] = weights.get(symbol, 0) if model else weights[symbol] * ratio / (p / 100)
        column = snapshot["symbols"].index(symbol)
        history = [row[column] for row in snapshot["prices"]]
        if snapshot["dates"][-1] == today:
            history[-1] = prices[symbol]
        else:
            history.append(prices[symbol])
        returns = pd.Series(history).pct_change().iloc[1:]
        asset_daily[symbol] = returns
        factor["volatility"] = finite(returns.std() * np.sqrt(TRADING_DAYS))
        factor["beta"] = (
            finite(returns.cov(bdaily.reindex(returns.index)) / variance)
            if variance > 1e-15
            else None
        )
        for asset in result["signals"]["asset_signals"]:
            if asset["symbol"] == symbol:
                sw, lw = run.parameters["short_window"], run.parameters["long_window"]
                signal_history = [
                    row[column] for row in snapshot.get("signal_prices", snapshot["prices"])
                ]
                if signal_dates[-1] == today:
                    signal_history[-1] = prices[symbol]
                else:
                    signal_history.append(prices[symbol])
                if len(signal_history) >= lw:
                    asset["short_ma"] = finite(
                        np.mean(np.asarray(signal_history[-sw:], dtype=float))
                    )
                    asset["long_ma"] = finite(
                        np.mean(np.asarray(signal_history[-lw:], dtype=float))
                    )
                    asset["signal"] = (
                        int(asset["short_ma"] > asset["long_ma"])
                        if asset["short_ma"] is not None and asset["long_ma"] is not None
                        else None
                    )
    correlations = pd.DataFrame(asset_daily).corr()
    result["correlation"] = {
        "symbols": list(correlations.columns),
        "matrix": [[finite(v) for v in row] for row in correlations.to_numpy()],
    }
    signal_history = result["signals"]["history"]
    if signal_history and signal_history[0]["date"] == today:
        signal_history.pop(0)
    if not signal_history or signal_history[0]["state"] != result["signals"]["current"]:
        signal_history.insert(0, {"date": today, "state": result["signals"]["current"]})
    votes = {a["symbol"]: a["signal"] for a in result["signals"]["asset_signals"]}
    ready_votes = [v for v in votes.values() if v is not None]
    signal_point = {
        "date": today,
        "share": finite(np.mean(ready_votes))
        if ready_votes and len(ready_votes) == len(votes)
        else None,
        "votes": votes,
    }
    signal_series = result["signals"]["series"]
    if signal_series and signal_series[-1]["date"] == today:
        signal_series[-1] = signal_point
    else:
        signal_series.append(signal_point)
    counts, edges = np.histogram(daily, bins=min(25, max(5, int(np.sqrt(len(daily))))))
    result["return_distribution"] = [
        {
            "return": float((edges[i] + edges[i + 1]) / 2),
            "count": int(count),
            "lower": float(edges[i]),
            "upper": float(edges[i + 1]),
        }
        for i, count in enumerate(counts)
    ]
    result["metadata"]["valuation_as_of"] = min(q[1] for q in usable.values()).isoformat()
    result["metadata"]["provisional"] = True
    result["metadata"]["partial_quotes"] = not set(
        snapshot.get("active_symbols", reference)
    ).issubset(usable)
    return result, True
