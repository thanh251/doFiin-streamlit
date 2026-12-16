"""Portfolio analytics from the executed holdings path, rather than constant target weights."""

from datetime import UTC, datetime, time

import numpy as np
import pandas as pd

from app.analytics.engine import TRADING_DAYS, finite, performance
from app.ledger import NY, initial_model, replay, summary, value_model


def build_ledger_analysis(
    prices,
    weights,
    benchmark_weights,
    start_date,
    risk_free,
    short_window,
    long_window,
    transactions,
    purchase_date,
    initial_capital,
    benchmark_transactions,
    benchmark_purchase_date,
    benchmark_capital,
):
    prices = prices.sort_index()
    benchmark_weights = (
        {benchmark_weights: 1.0} if isinstance(benchmark_weights, str) else benchmark_weights
    )
    symbols = sorted(set(weights) | {t["symbol"] for t in transactions})
    now = datetime.now(UTC)
    primary = initial_model(
        prices, weights, purchase_date or start_date, initial_capital, transactions
    )
    reference = initial_model(
        prices,
        benchmark_weights,
        benchmark_purchase_date or start_date,
        benchmark_capital,
        benchmark_transactions,
    )
    ppath, _ = value_model(
        prices.loc[prices.index >= pd.Timestamp(primary["start_date"])],
        primary,
        daily=True,
        now=now,
    )
    bpath, _ = value_model(
        prices.loc[prices.index >= pd.Timestamp(reference["start_date"])],
        reference,
        daily=True,
        now=now,
    )
    paths = pd.concat([ppath.rename("p"), bpath.rename("b")], axis=1).dropna()
    shown = paths.loc[paths.index >= pd.Timestamp(start_date)]
    if shown.empty:
        raise ValueError("Chưa có giá chung để định giá các vị thế trong kỳ này.")

    def baseline(series, capital):
        earlier = series.loc[series.index < shown.index[0]].dropna()
        return float(earlier.iloc[-1]) if len(earlier) else float(capital)

    pbase, bbase = baseline(ppath, initial_capital), baseline(bpath, benchmark_capital)
    if pbase <= 0 or bbase <= 0:
        raise ValueError("Giá trị đầu kỳ phải dương để tính lợi suất.")
    primary["period_base_value"], reference["period_base_value"] = pbase, bbase
    pg, bg = shown.p / pbase, shown.b / bbase
    daily, bdaily = pg.pct_change(fill_method=None), bg.pct_change(fill_method=None)
    daily.iloc[0], bdaily.iloc[0] = pg.iloc[0] - 1, bg.iloc[0] - 1
    metrics = performance(pg, daily, risk_free)
    if len(shown) < 2:
        metrics.update(annualized_return=None, annualized_volatility=None, sharpe_ratio=None)
    variance = bdaily.var()
    beta = finite(daily.cov(bdaily) / variance) if variance > 1e-15 else None
    rf = (1 + risk_free) ** (1 / TRADING_DAYS) - 1
    metrics.update(
        benchmark_return=finite(bg.iloc[-1] - 1),
        excess_return=finite(pg.iloc[-1] - bg.iloc[-1]),
        beta=beta,
        capm_alpha=finite(((daily.mean() - rf) - beta * (bdaily.mean() - rf)) * TRADING_DAYS)
        if beta is not None
        else None,
    )
    full = ppath / pbase * 100
    ma_short, ma_long = full.rolling(short_window).mean(), full.rolling(long_window).mean()
    states = pd.Series(
        np.where(
            ma_short > ma_long * 1.005,
            "BULLISH",
            np.where(ma_short < ma_long * 0.995, "BEARISH", "NEUTRAL"),
        ),
        index=full.index,
    )
    pv, bv = (
        daily.rolling(20).std() * np.sqrt(TRADING_DAYS),
        bdaily.rolling(20).std() * np.sqrt(TRADING_DAYS),
    )
    rb = daily.rolling(20).cov(bdaily) / bdaily.rolling(20).var()
    dd, bdd = pg / pg.cummax().clip(lower=1) - 1, bg / bg.cummax().clip(lower=1) - 1
    rows = [
        {
            "date": day.date().isoformat(),
            "portfolio": finite(pg.loc[day] * 100),
            "benchmark": finite(bg.loc[day] * 100),
            "drawdown": finite(dd.loc[day]),
            "benchmark_drawdown": finite(bdd.loc[day]),
            "volatility": finite(pv.get(day)),
            "benchmark_volatility": finite(bv.get(day)),
            "rolling_beta": finite(rb.get(day)),
            "ma_short": finite(ma_short.get(day)),
            "ma_long": finite(ma_long.get(day)),
        }
        for day in shown.index
    ]
    cutoff = datetime.combine(shown.index[-1].date(), time(16), NY).astimezone(UTC)
    if shown.index[-1].date() == now.astimezone(NY).date():
        cutoff = now
    last_prices = {
        s: finite(prices[s].loc[: shown.index[-1]].dropna().iloc[-1])
        for s in prices
        if not prices[s].loc[: shown.index[-1]].dropna().empty
    }
    book, bench_book = (
        summary(primary, last_prices, cutoff),
        summary(reference, last_prices, cutoff),
    )
    current = {r["symbol"]: r for r in book["positions"]}
    current_weights = {s: current.get(s, {}).get("weight") or 0 for s in symbols}
    asset_returns = prices[symbols].pct_change(fill_method=None).reindex(shown.index)
    short_assets, long_assets = (
        prices[symbols].rolling(short_window).mean(),
        prices[symbols].rolling(long_window).mean(),
    )
    votes = (
        (short_assets > long_assets).astype(float).where(short_assets.notna() & long_assets.notna())
    )
    signal_rows, factors = [], []
    for s in symbols:
        history = prices[s].loc[: shown.index[-1]].dropna()
        in_period = history.loc[history.index >= shown.index[0]]
        factors.append(
            {
                "symbol": s,
                "weight": current_weights[s],
                "beta": finite(asset_returns[s].cov(bdaily) / variance)
                if variance > 1e-15
                else None,
                "momentum": finite(history.iloc[-22] / history.iloc[-253] - 1)
                if len(history) >= 253
                else None,
                "period_return": finite(in_period.iloc[-1] / in_period.iloc[0] - 1)
                if len(in_period)
                else None,
                "contribution": None,
                "volatility": finite(asset_returns[s].std() * np.sqrt(TRADING_DAYS)),
            }
        )
        signal_rows.append(
            {
                "symbol": s,
                "short_ma": finite(short_assets[s].loc[shown.index[-1]]),
                "long_ma": finite(long_assets[s].loc[shown.index[-1]]),
                "signal": finite(votes[s].loc[shown.index[-1]]),
            }
        )
    events, last = [], None
    for day, state in states.reindex(shown.index).items():
        if state != last:
            events.append({"date": day.date().isoformat(), "state": state})
            last = state
    corr = asset_returns.corr()
    distribution = []
    if len(daily):
        counts, edges = np.histogram(daily, bins=min(25, max(5, int(np.sqrt(len(daily))))))
        distribution = [
            {
                "return": finite((edges[i] + edges[i + 1]) / 2),
                "count": int(c),
                "lower": float(edges[i]),
                "upper": float(edges[i + 1]),
            }
            for i, c in enumerate(counts)
        ]
    bases = {
        s: float(prices[s].loc[prices.index >= shown.index[0]].dropna().iloc[0])
        for s in prices
        if not prices[s].loc[prices.index >= shown.index[0]].dropna().empty
    }
    active = {
        s
        for model in (primary, reference)
        for s, r in replay(model, now)["positions"].items()
        if r["quantity"] > 0
    }
    bweights = {r["symbol"]: r["weight"] or 0 for r in bench_book["positions"]}
    return {
        "metrics": metrics,
        "return_distribution": distribution,
        "series": rows,
        "growth_series": [{k: row[k] for k in ("date", "portfolio", "benchmark")} for row in rows],
        "ledger": book,
        "factors": factors,
        "momentum_12_1": None,
        "correlation": {
            "symbols": symbols,
            "matrix": [[finite(v) for v in row] for row in corr.to_numpy()],
        },
        "signals": {
            "current": str(states.loc[shown.index[-1]]),
            "history": list(reversed(events[-12:])),
            "short_window": short_window,
            "long_window": long_window,
            "asset_signals": signal_rows,
            "series": [
                {
                    "date": day.date().isoformat(),
                    "share": finite(votes.loc[day].mean())
                    if votes.loc[day].notna().all()
                    else None,
                    "votes": {s: finite(votes.loc[day, s]) for s in symbols},
                }
                for day in shown.index
            ],
        },
        "snapshot": {
            "symbols": symbols,
            "weights": [current_weights[s] for s in symbols],
            "benchmark_weights": bweights,
            "base_prices": bases,
            "last_prices": last_prices,
            "dates": [d.date().isoformat() for d in shown.index],
            "prices": [
                [finite(v) for v in row] for row in prices.reindex(shown.index)[symbols].to_numpy()
            ],
            "benchmark_prices": (bg * 100).tolist(),
            "portfolio_growth": pg.tolist(),
            "signal_prices": [
                [finite(v) for v in row] for row in prices[symbols].tail(long_window).to_numpy()
            ],
            "signal_dates": [d.date().isoformat() for d in prices.tail(long_window).index],
            "signal_growth": [finite(v) for v in full.tail(long_window)],
            "execution_signals": (ma_short > ma_long)
            .shift(1, fill_value=False)
            .reindex(shown.index)
            .astype(int)
            .tolist(),
            "ledger_model": primary,
            "benchmark_ledger_model": reference,
            "price_adjustment": "raw",
            "active_symbols": sorted(active),
        },
    }
