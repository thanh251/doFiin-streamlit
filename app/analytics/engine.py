"""Financial calculations for educational model portfolios. All inputs are adjusted closes."""

import math

import numpy as np
import pandas as pd
from scipy.optimize import minimize

TRADING_DAYS = 252


def finite(value):
    if value is None or not math.isfinite(float(value)):
        return None
    return float(value)


def performance(growth, daily_returns, annual_risk_free=0.02):
    values = np.asarray(growth, dtype=float)
    returns = np.asarray(daily_returns, dtype=float)
    n = len(returns)
    daily_rf = (1 + annual_risk_free) ** (1 / TRADING_DAYS) - 1
    sigma = float(np.std(returns, ddof=1)) if n > 1 else 0.0
    peaks = np.maximum.accumulate(np.r_[1.0, values])[1:]
    drawdown = values / peaks - 1
    return {
        "total_return": finite(values[-1] - 1),
        "annualized_return": finite(values[-1] ** (TRADING_DAYS / max(n, 1)) - 1),
        "annualized_volatility": finite(sigma * np.sqrt(TRADING_DAYS)),
        "sharpe_ratio": finite((returns.mean() - daily_rf) / sigma * np.sqrt(TRADING_DAYS))
        if sigma > 1e-12
        else None,
        "max_drawdown": finite(drawdown.min()),
    }


def profile_growth_series(
    prices,
    weights,
    benchmark_weights,
    requested_start,
    portfolio_start,
    benchmark_start,
    transactions=None,
    initial_capital=10000,
    benchmark_transactions=None,
    benchmark_capital=10000,
):
    """Plot each profile from its own purchase date on one calendar axis."""
    prices = prices.sort_index().dropna()
    purchase_start = portfolio_start or requested_start
    benchmark_purchase_start = benchmark_start or requested_start
    portfolio_start = max(requested_start, portfolio_start or requested_start)
    benchmark_start = max(requested_start, benchmark_start or requested_start)

    def normalized_profile(allocations, start):
        shown = prices.loc[prices.index >= pd.Timestamp(start)]
        symbols = list(allocations)
        allocated = sum(allocations.values())
        weights_array = np.asarray([allocations[symbol] for symbol in symbols], dtype=float)
        return (shown[symbols] / shown[symbols].iloc[0]).dot(weights_array) + max(
            0.0, 1.0 - allocated
        )

    portfolio = (
        transaction_values(prices, weights, purchase_start, transactions, initial_capital)
        if transactions
        else normalized_profile(weights, portfolio_start)
    )
    if transactions:
        portfolio = portfolio.loc[portfolio.index >= pd.Timestamp(portfolio_start)]
        portfolio = portfolio / portfolio.iloc[0]
    benchmark = (
        transaction_values(
            prices,
            benchmark_weights,
            benchmark_purchase_start,
            benchmark_transactions,
            benchmark_capital,
        )
        if benchmark_transactions
        else normalized_profile(benchmark_weights, benchmark_start)
    )
    if benchmark_transactions:
        benchmark = benchmark.loc[benchmark.index >= pd.Timestamp(benchmark_start)]
        benchmark = benchmark / benchmark.iloc[0]
    dates = portfolio.index.union(benchmark.index)
    return [
        {
            "date": timestamp.date().isoformat(),
            "portfolio": finite(portfolio.loc[timestamp] * 100)
            if timestamp in portfolio.index
            else None,
            "benchmark": finite(benchmark.loc[timestamp] * 100)
            if timestamp in benchmark.index
            else None,
        }
        for timestamp in dates
    ]


def transaction_values(prices, weights, start, transactions, initial_capital):
    """Daily value and holdings for a paper portfolio; trades execute at entered fill prices."""
    shown = prices.sort_index().dropna().loc[lambda frame: frame.index >= pd.Timestamp(start)]
    if shown.empty:
        raise ValueError("No prices available on or after the portfolio purchase date.")
    capital = float(initial_capital)
    shares = {
        symbol: capital * weight / float(shown[symbol].iloc[0])
        for symbol, weight in weights.items()
    }
    cash = capital * (1 - sum(weights.values()))
    flows = {symbol: 0.0 for symbol in weights}
    asset_values = []
    asset_flows = []
    ordered = sorted(enumerate(transactions), key=lambda item: (item[1]["date"], item[0]))
    if any(item["date"] < shown.index[0].date().isoformat() for _, item in ordered):
        raise ValueError("A trade predates the first available portfolio price.")
    values = []
    cursor = 0
    for day, row in shown.iterrows():
        while cursor < len(ordered) and ordered[cursor][1]["date"] <= day.date().isoformat():
            trade = ordered[cursor][1]
            symbol = trade["symbol"]
            if symbol not in row.index:
                raise ValueError(f"No price history for traded asset {symbol}.")
            quantity, price, fee = map(float, (trade["quantity"], trade["price"], trade["fee"]))
            if trade["side"] == "BUY":
                cost = quantity * price + fee
                if cost > cash + 0.01:
                    raise ValueError(
                        f"Insufficient USD cash for {symbol} purchase on {trade['date']}."
                    )
                cash -= cost
                flows[symbol] = flows.get(symbol, 0) - cost
                shares[symbol] = shares.get(symbol, 0) + quantity
            else:
                if quantity > shares.get(symbol, 0) + 1e-6:
                    raise ValueError(f"Insufficient {symbol} shares for sale on {trade['date']}.")
                shares[symbol] -= quantity
                cash += quantity * price - fee
                flows[symbol] = flows.get(symbol, 0) + quantity * price - fee
            if cash < -0.01:
                raise ValueError("Trade fees exceed available USD cash.")
            cursor += 1
        current_assets = {
            symbol: quantity * float(row[symbol]) for symbol, quantity in shares.items()
        }
        asset_values.append(current_assets)
        asset_flows.append(flows.copy())
        values.append(cash + sum(current_assets.values()))
    if cursor < len(ordered):
        raise ValueError("A trade is later than the available price history.")
    result = pd.Series(values, index=shown.index)
    normalized = result / capital
    normalized.attrs["cash"] = cash
    normalized.attrs["shares"] = shares
    normalized.attrs["asset_values"] = pd.DataFrame(asset_values, index=shown.index).fillna(0)
    normalized.attrs["asset_flows"] = pd.DataFrame(asset_flows, index=shown.index).fillna(0)
    return normalized


def build_analysis(
    prices,
    weights,
    benchmark,
    start_date,
    risk_free=0.02,
    short_window=20,
    long_window=50,
    transactions=None,
    purchase_date=None,
    initial_capital=10000,
    benchmark_transactions=None,
    benchmark_purchase_date=None,
    benchmark_capital=10000,
):
    if transactions or benchmark_transactions or not weights or not benchmark:
        from app.ledger_analysis import build_ledger_analysis

        return build_ledger_analysis(
            prices,
            weights,
            benchmark,
            start_date,
            risk_free,
            short_window,
            long_window,
            transactions or [],
            purchase_date,
            initial_capital,
            benchmark_transactions or [],
            benchmark_purchase_date,
            benchmark_capital,
        )
    symbols = list(weights)
    prices = prices.sort_index().dropna()
    if len(prices) < long_window + 2:
        raise ValueError("Không đủ dữ liệu để tính đường trung bình dài.")
    w = np.asarray([weights[symbol] for symbol in symbols], dtype=float)
    cash_weight = max(0.0, 1.0 - float(w.sum()))
    selection = prices.index >= pd.Timestamp(start_date)
    shown = prices.loc[selection]
    if len(shown) < 5:
        raise ValueError("Cần ít nhất 5 phiên giá chung trong khoảng thời gian đã chọn.")
    full_growth = (prices[symbols] / shown[symbols].iloc[0]).dot(w) + cash_weight
    if transactions:
        traded_growth = transaction_values(
            prices, weights, purchase_date or start_date, transactions, initial_capital
        )
        full_growth = traded_growth.reindex(prices.index).ffill()
        final_value = float(traded_growth.iloc[-1]) * initial_capital
        current_weights = {
            symbol: quantity * float(prices[symbol].iloc[-1]) / final_value
            for symbol, quantity in traded_growth.attrs["shares"].items()
        }
    else:
        final_asset_values = (shown[symbols].iloc[-1] / shown[symbols].iloc[0]) * w
        final_total = float(final_asset_values.sum()) + cash_weight
        current_weights = {
            symbol: float(final_asset_values[symbol]) / final_total for symbol in symbols
        }
    short = full_growth.rolling(short_window).mean()
    long = full_growth.rolling(long_window).mean()
    states = pd.Series(
        np.where(
            short > long * 1.005, "BULLISH", np.where(short < long * 0.995, "BEARISH", "NEUTRAL")
        ),
        index=prices.index,
    )
    selection = prices.index >= pd.Timestamp(start_date)
    shown = prices.loc[selection]
    if len(shown) < 5:
        raise ValueError("Cần ít nhất 5 phiên giá chung trong khoảng thời gian đã chọn.")
    normalized = shown[symbols] / shown[symbols].iloc[0]
    growth = (
        full_growth.loc[shown.index] / full_growth.loc[shown.index[0]]
        if transactions
        else normalized.dot(w) + cash_weight
    )
    benchmark_weights = {benchmark: 1.0} if isinstance(benchmark, str) else benchmark
    benchmark_symbols = list(benchmark_weights)
    benchmark_allocated = sum(benchmark_weights.values())
    benchmark_growth = (shown[benchmark_symbols] / shown[benchmark_symbols].iloc[0]).dot(
        np.asarray([benchmark_weights[symbol] for symbol in benchmark_symbols], dtype=float)
    ) + max(0.0, 1.0 - benchmark_allocated)
    if benchmark_transactions:
        benchmark_traded = transaction_values(
            prices,
            benchmark_weights,
            benchmark_purchase_date or start_date,
            benchmark_transactions,
            benchmark_capital,
        )
        benchmark_growth = benchmark_traded.loc[shown.index] / benchmark_traded.loc[shown.index[0]]
    daily = growth.pct_change().iloc[1:]
    benchmark_returns = benchmark_growth.pct_change().iloc[1:]
    asset_returns = shown[symbols].pct_change().iloc[1:]
    variance = float(benchmark_returns.var(ddof=1))
    beta = finite(daily.cov(benchmark_returns) / variance) if variance > 1e-15 else None
    rf_daily = (1 + risk_free) ** (1 / TRADING_DAYS) - 1
    capm_alpha = (
        finite(
            ((daily.mean() - rf_daily) - beta * (benchmark_returns.mean() - rf_daily))
            * TRADING_DAYS
        )
        if beta is not None
        else None
    )
    metrics = performance(growth, daily, risk_free)
    metrics.update(
        {
            "benchmark_return": finite(benchmark_growth.iloc[-1] - 1),
            "excess_return": finite(growth.iloc[-1] - benchmark_growth.iloc[-1]),
            "beta": beta,
            "capm_alpha": capm_alpha,
        }
    )
    peaks = growth.cummax()
    rolling_vol = daily.rolling(20).std() * np.sqrt(TRADING_DAYS)
    rolling_beta = daily.rolling(20).cov(benchmark_returns) / benchmark_returns.rolling(20).var()
    benchmark_vol = benchmark_returns.rolling(20).std() * np.sqrt(TRADING_DAYS)
    benchmark_peaks = benchmark_growth.cummax()
    asset_short = prices[symbols].rolling(short_window).mean()
    asset_long = prices[symbols].rolling(long_window).mean()
    ready_assets = asset_short.notna() & asset_long.notna()
    asset_votes = (asset_short > asset_long).astype(float).where(ready_assets)
    signal_share = asset_votes.mean(axis=1).where(ready_assets.all(axis=1))
    # Scale warm-up MA values to the same chart index used for the visible portfolio.
    ma_scale = 100 / full_growth.loc[shown.index[0]]
    rows = []
    for timestamp in shown.index:
        rows.append(
            {
                "date": timestamp.date().isoformat(),
                "portfolio": finite(growth.loc[timestamp] * 100),
                "benchmark": finite(benchmark_growth.loc[timestamp] * 100),
                "drawdown": finite(growth.loc[timestamp] / peaks.loc[timestamp] - 1),
                "volatility": finite(rolling_vol.get(timestamp)),
                "rolling_beta": finite(rolling_beta.get(timestamp)),
                "benchmark_drawdown": finite(
                    benchmark_growth.loc[timestamp] / benchmark_peaks.loc[timestamp] - 1
                ),
                "benchmark_volatility": finite(benchmark_vol.get(timestamp)),
                "ma_short": finite(short.loc[timestamp] * ma_scale),
                "ma_long": finite(long.loc[timestamp] * ma_scale),
            }
        )
    factors = []
    for symbol in symbols:
        all_series = prices[symbol]
        momentum = (
            finite(all_series.iloc[-22] / all_series.iloc[-253] - 1)
            if len(all_series) >= 253
            else None
        )
        factors.append(
            {
                "symbol": symbol,
                "weight": current_weights.get(symbol, 0),
                "beta": finite(asset_returns[symbol].cov(benchmark_returns) / variance)
                if variance > 1e-15
                else None,
                "momentum": momentum,
                "period_return": finite(normalized[symbol].iloc[-1] - 1),
                "contribution": finite(
                    (
                        traded_growth.attrs["asset_values"].loc[shown.index[-1], symbol]
                        - traded_growth.attrs["asset_values"].loc[shown.index[0], symbol]
                        + traded_growth.attrs["asset_flows"].loc[shown.index[-1], symbol]
                        - traded_growth.attrs["asset_flows"].loc[shown.index[0], symbol]
                    )
                    / (float(traded_growth.loc[shown.index[0]]) * initial_capital)
                )
                if transactions
                else None,
                "volatility": finite(asset_returns[symbol].std() * np.sqrt(TRADING_DAYS)),
            }
        )
    history = []
    last = None
    for timestamp, state in states.loc[shown.index].items():
        if state != last:
            history.append({"date": timestamp.date().isoformat(), "state": str(state)})
            last = state
    index_momentum = (
        finite(full_growth.iloc[-22] / full_growth.iloc[-253] - 1)
        if len(full_growth) >= 253
        else None
    )
    counts, edges = np.histogram(daily.to_numpy(), bins=min(25, max(5, int(np.sqrt(len(daily))))))
    return {
        "return_distribution": [
            {
                "return": finite((edges[i] + edges[i + 1]) / 2),
                "count": int(count),
                "lower": finite(edges[i]),
                "upper": finite(edges[i + 1]),
            }
            for i, count in enumerate(counts)
        ],
        "metrics": metrics,
        "series": rows,
        "correlation": {
            "symbols": symbols,
            "matrix": [
                [finite(value) for value in line] for line in asset_returns.corr().to_numpy()
            ],
        },
        "factors": factors,
        "momentum_12_1": index_momentum,
        "signals": {
            "current": str(states.iloc[-1]),
            "history": list(reversed(history[-12:])),
            "asset_signals": [
                {
                    "symbol": symbol,
                    "short_ma": finite(asset_short[symbol].iloc[-1]),
                    "long_ma": finite(asset_long[symbol].iloc[-1]),
                    "signal": int(asset_votes[symbol].iloc[-1])
                    if ready_assets[symbol].iloc[-1]
                    else None,
                }
                for symbol in symbols
            ],
            "series": [
                {
                    "date": timestamp.date().isoformat(),
                    "share": finite(signal_share.loc[timestamp]),
                    "votes": {
                        symbol: finite(asset_votes.loc[timestamp, symbol]) for symbol in symbols
                    },
                }
                for timestamp in shown.index
            ],
            "short_window": short_window,
            "long_window": long_window,
        },
        "snapshot": {
            "signal_prices": prices[symbols].tail(long_window).to_numpy().tolist(),
            "signal_dates": [day.date().isoformat() for day in prices.tail(long_window).index],
            "signal_growth": (full_growth * ma_scale).tail(long_window).tolist(),
            "symbols": symbols,
            "weights": [weights[s] for s in symbols],
            "benchmark_weights": benchmark_weights,
            "base_prices": {symbol: float(shown[symbol].iloc[0]) for symbol in prices.columns},
            "last_prices": {symbol: float(shown[symbol].iloc[-1]) for symbol in prices.columns},
            "dates": [timestamp.date().isoformat() for timestamp in shown.index],
            "prices": shown[symbols].to_numpy().tolist(),
            "benchmark_prices": (benchmark_growth * 100).tolist(),
            # A signal at close t can only be used for an execution at close t+1.
            "execution_signals": (short > long)
            .shift(1, fill_value=False)
            .loc[shown.index]
            .astype(int)
            .tolist(),
        },
    }


def held_snapshot(snapshot):
    """Hypothetical strategies on a ledger use its current invested universe."""
    if not snapshot.get("ledger_model"):
        return snapshot
    keep = [i for i, weight in enumerate(snapshot["weights"]) if weight > 0]
    return {
        **snapshot,
        "symbols": [snapshot["symbols"][i] for i in keep],
        "weights": [snapshot["weights"][i] for i in keep],
        "prices": [[row[i] for i in keep] for row in snapshot["prices"]],
    }


def backtest(
    snapshot,
    strategy,
    initial_capital,
    fee_bps,
    slippage_bps,
    rebalance_frequency,
    risk_free,
    allocation_schedule=None,
):
    snapshot = held_snapshot(snapshot) if allocation_schedule is None else snapshot
    prices = np.asarray(snapshot["prices"], dtype=float)
    if not np.isfinite(prices).all() or prices.shape[1] == 0 or len(prices) < 2:
        raise ValueError("Chưa có đủ lịch sử giá chung cho các tài sản để mô phỏng/tối ưu.")
    weights = np.asarray(snapshot["weights"], dtype=float)
    dates = snapshot["dates"]
    signals = snapshot["execution_signals"]
    units = np.zeros(len(weights))
    cash = float(initial_capital)
    exposure = 0
    previous_target = np.zeros(len(weights))
    if allocation_schedule is not None:
        planned = np.asarray(allocation_schedule, dtype=float)
        if (
            planned.shape != prices.shape
            or not np.isfinite(planned).all()
            or (planned < -1e-9).any()
            or (planned.sum(axis=1) > 1 + 1e-8).any()
        ):
            raise ValueError("Lịch phân bổ chiến lược không hợp lệ.")
    rate = (fee_bps + slippage_bps) / 10000
    curve, trades = [], []
    total_cost = 0.0
    for i, (day, quote) in enumerate(zip(dates, prices, strict=True)):
        holdings = units * quote
        value = float(holdings.sum() + cash)
        desired = 1 if strategy == "BUY_AND_HOLD" else int(signals[i])
        target_weights = weights * desired if allocation_schedule is None else planned[i]
        desired = int(target_weights.sum() > 1e-12)
        changed = allocation_schedule is not None and not np.allclose(
            target_weights, previous_target, atol=1e-8
        )
        monthly = rebalance_frequency == "MONTHLY" and i > 0 and day[:7] != dates[i - 1][:7]
        if i == 0 or desired != exposure or (monthly and desired) or changed:
            # Solve after-cost equity, including turnover costs, rather than spending more than cash.
            low, high = 0.0, value
            for _ in range(45):
                middle = (low + high) / 2
                cost = float(np.abs(target_weights * middle - holdings).sum()) * rate
                if middle + cost > value:
                    high = middle
                else:
                    low = middle
            after_cost = (low + high) / 2
            target = target_weights * after_cost
            turnover = float(np.abs(target - holdings).sum())
            cost = value - after_cost
            units = target / quote
            cash = after_cost - float(target.sum())
            if turnover > 1e-5:
                trades.append(
                    {
                        "date": day,
                        "action": "INVEST"
                        if desired and not exposure
                        else "CASH"
                        if not desired
                        else "REBALANCE",
                        "turnover": finite(turnover),
                        "cost": finite(cost),
                    }
                )
            total_cost += cost
            exposure = desired
            value = after_cost
        previous_target = target_weights.copy()
        curve.append(float(value))
    normalized = np.asarray(curve) / initial_capital
    daily = np.diff(curve) / np.asarray(curve[:-1])
    metrics = performance(normalized, daily, risk_free)
    benchmark = np.asarray(snapshot["benchmark_prices"], dtype=float)
    benchmark = benchmark / benchmark[0] * initial_capital
    metrics.update(
        {
            "final_value": finite(curve[-1]),
            "total_cost": finite(total_cost),
            "trade_count": len(trades),
            "benchmark_return": finite(benchmark[-1] / initial_capital - 1),
        }
    )
    peaks = np.maximum.accumulate(np.r_[initial_capital, curve])[1:]
    return {
        "metrics": metrics,
        "series": [
            {
                "date": day,
                "strategy": finite(value),
                "benchmark": finite(bench),
                "drawdown": finite(value / peak - 1),
            }
            for day, value, bench, peak in zip(dates, curve, benchmark, peaks, strict=True)
        ],
        "trades": trades,
        "assumptions": {
            "execution": "Tín hiệu cuối phiên trước; khớp giả lập tại giá đóng cửa phiên tiếp theo.",
            "fees": "Phí và slippage tính trên tổng giá trị mua/bán; benchmark chưa trừ phí.",
            "rebalance": rebalance_frequency,
        },
    }


def optimize(snapshot, risk_free, max_weight=1.0):
    snapshot = held_snapshot(snapshot)
    prices = np.asarray(snapshot["prices"], dtype=float)
    if not np.isfinite(prices).all() or prices.shape[1] == 0 or len(prices) < 2:
        raise ValueError("Chưa có đủ lịch sử giá chung cho các tài sản để mô phỏng/tối ưu.")
    returns = prices[1:] / prices[:-1] - 1
    n = returns.shape[1]
    invested_weight = sum(snapshot["weights"])
    if invested_weight <= 0:
        raise ValueError("Danh mục chưa có vị thế đang nắm giữ để tối ưu.")
    if max_weight * n < invested_weight - 1e-10:
        raise ValueError("Giới hạn tỷ trọng khiến bài toán không có nghiệm.")
    mean = returns.mean(axis=0) * TRADING_DAYS
    covariance = np.atleast_2d(np.cov(returns, rowvar=False)) * TRADING_DAYS

    def objective(w):
        sigma = float(np.sqrt(max(0.0, w @ covariance @ w)))
        return -(float(w @ mean) - risk_free) / max(sigma, 1e-10)

    solution = minimize(
        objective,
        np.ones(n) * invested_weight / n,
        method="SLSQP",
        bounds=[(0, max_weight)] * n,
        constraints=[{"type": "eq", "fun": lambda w: w.sum() - invested_weight}],
    )
    if not solution.success:
        raise ValueError("Bộ tối ưu chưa hội tụ. Hãy thay đổi giới hạn hoặc khoảng thời gian.")
    units = np.round(np.maximum(solution.x, 0) * 10**10).astype("int64")
    units[np.argmax(units)] += round(invested_weight * 10**10) - units.sum()
    return {
        "weights": [
            {"symbol": symbol, "weight": f"{unit / 10**10:.10f}"}
            for symbol, unit in zip(snapshot["symbols"], units, strict=True)
        ],
        "estimated_sharpe": finite(-objective(solution.x)),
        "warning": "Tối ưu trên dữ liệu quá khứ, không bảo đảm hiệu suất tương lai.",
    }
