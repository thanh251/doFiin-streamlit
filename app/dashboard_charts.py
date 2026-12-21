"""Intraday chart intervals derived from Alpaca trades/bars, separate from daily metrics."""

from datetime import timedelta
from threading import Lock
from time import monotonic

import numpy as np
import pandas as pd
import requests

from app.analytics.engine import finite
from app.chart_sampling import SECOND_INTERVALS, sample_rows
from app.ledger import value_model


def alpaca_trades(symbols, settings, start, end):
    if not settings.alpaca_api_key or not settings.alpaca_api_secret:
        raise ValueError("Chưa cấu hình Alpaca để tải giao dịch theo giây.")
    params = {
        "symbols": ",".join(sorted(symbols)),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "feed": "iex",
        "limit": 10000,
        "sort": "asc",
    }
    headers = {
        "APCA-API-KEY-ID": settings.alpaca_api_key,
        "APCA-API-SECRET-KEY": settings.alpaca_api_secret,
    }
    records, deadline = [], monotonic() + 25
    for _ in range(15):
        if monotonic() >= deadline:
            raise ValueError("Tải giao dịch theo giây quá lâu; dữ liệu chưa đủ để vẽ.")
        try:
            response = requests.get(
                "https://data.alpaca.markets/v2/stocks/trades",
                params=params,
                headers=headers,
                timeout=min(10, deadline - monotonic()),
            )
            response.raise_for_status()
            data = response.json()
            for symbol, trades in data.get("trades", {}).items():
                if symbol not in symbols:
                    continue
                for trade in trades:
                    price = float(trade["p"])
                    if np.isfinite(price) and price > 0:
                        records.append((pd.Timestamp(trade["t"]), symbol, price))
        except (requests.RequestException, ValueError, KeyError, TypeError):
            raise ValueError("Không lấy được lịch sử giao dịch IEX theo giây từ Alpaca.") from None
        token = data.get("next_page_token")
        if not token:
            break
        params["page_token"] = token
    else:
        raise ValueError("Lịch sử giao dịch vượt giới hạn tải; không dùng trang dữ liệu thiếu.")
    return records


class SecondPrices:
    def __init__(self, settings, stream):
        self.settings, self.stream = settings, stream
        self.lock, self.cache = Lock(), {}

    def get(self, symbols, now):
        self.stream.subscribe(symbols)
        key = (tuple(sorted(symbols)), now.date().isoformat())
        start = now - timedelta(minutes=15, seconds=60)
        with self.lock:
            cached = self.cache.get(key)
            if not cached or monotonic() - cached[0] >= 30:
                records = alpaca_trades(symbols, self.settings, start, now)
                if len(self.cache) >= 8:
                    self.cache.pop(next(iter(self.cache)))
                self.cache[key] = (monotonic(), records)
            records = list(self.cache[key][1])
        live = self.stream.history_snapshot(symbols, start)
        for symbol, trades in live.items():
            records.extend((pd.Timestamp(timestamp), symbol, price) for price, timestamp in trades)
        if not records:
            raise ValueError(
                "Chưa có giao dịch IEX trong 15 phút gần đây; không tạo giá theo giây giả."
            )
        frame = pd.DataFrame(records, columns=["date", "symbol", "price"])
        frame["date"] = pd.to_datetime(frame.date, utc=True)
        frame = frame.loc[(frame.date >= pd.Timestamp(start)) & (frame.date <= pd.Timestamp(now))]
        frame = frame.sort_values("date").drop_duplicates(["date", "symbol"], keep="last")
        frame = frame.pivot_table(index="date", columns="symbol", values="price", aggfunc="last")
        # Label a bucket by its end, so no point incorporates a later trade.
        frame = frame.resample("1s", closed="right", label="right").last()
        frame = frame.reindex(columns=sorted(symbols)).ffill(limit=60)
        return frame.loc[frame.index <= pd.Timestamp(now)]


def chart_payload(frame, snapshot, interval, now, raw_prices=False, window_seconds=None):
    frame = frame.sort_index().loc[frame.index <= pd.Timestamp(now)].copy()
    is_seconds = interval in SECOND_INTERVALS
    seconds = window_seconds or (900 if is_seconds else 86400)
    anchor = (
        min(pd.Timestamp(now), frame.index[-1])
        if not frame.empty and not is_seconds
        else pd.Timestamp(now)
    )
    frame = frame.loc[frame.index >= anchor - pd.Timedelta(seconds=seconds)]
    if not is_seconds and window_seconds == 86400:
        # "Latest session" excludes the tail of the previous trading day.
        session_day = anchor.tz_convert("America/New_York").date()
        frame = frame.loc[frame.index.tz_convert("America/New_York").date == session_day]
    if snapshot.get("dates"):
        frame = frame.loc[frame.index >= pd.Timestamp(snapshot["dates"][0], tz="UTC")]
    if frame.empty:
        raise ValueError("Không có dữ liệu Alpaca trong cửa sổ đã chọn.")
    if not is_seconds:
        frame = frame.reindex(pd.date_range(frame.index[0], frame.index[-1], freq="min"))
    relevant = set(snapshot["symbols"]) | set(snapshot["benchmark_weights"])
    for key in ("ledger_model", "benchmark_ledger_model"):
        model = snapshot.get(key) or {}
        relevant.update(model.get("initial_positions", {}))
        relevant.update(t["symbol"] for t in model.get("transactions", []))
    frame = frame.loc[:, [s for s in frame if s in relevant]]
    raw = frame.copy()
    if (is_seconds or raw_prices) and not snapshot.get("ledger_model"):
        references = snapshot.get("live_reference", {})
        for symbol in frame:
            if symbol not in references:
                raise ValueError("Chưa có tham chiếu giá điều chỉnh cho biểu đồ theo giây.")
            ref = references[symbol]
            frame[symbol] *= ref["last_adjusted"] / ref["last_raw"]
    primary = dict(zip(snapshot["symbols"], snapshot["weights"], strict=True))
    benchmark = snapshot["benchmark_weights"]
    required = set(primary) | set(benchmark)
    if not snapshot.get("ledger_model") and not required.issubset(frame.columns):
        raise ValueError("Thiếu tài sản trong dữ liệu biểu đồ Alpaca.")
    valid = (
        pd.Series(True, index=frame.index)
        if snapshot.get("ledger_model")
        else frame[list(required)].notna().all(axis=1)
    )
    if valid.sum() < 2:
        raise ValueError("Chưa đủ hai điểm giá chung để vẽ; không lấp giá từ tương lai.")
    frame = frame.loc[frame.index >= valid[valid].index[0]]
    valid = valid.reindex(frame.index)

    def value(weights, model=None):
        if model:
            values, _ = value_model(frame, model, now=now)
            return values
        result = pd.Series(max(0, 1 - sum(weights.values())), index=frame.index)
        for symbol, weight in weights.items():
            result += weight * frame[symbol] / snapshot["base_prices"][symbol]
        result = result.where(valid)
        return result / result.iloc[0] * 100

    p, b = (
        value(primary, snapshot.get("ledger_model")),
        value(benchmark, snapshot.get("benchmark_ledger_model")),
    )
    valid = p.notna() & b.notna()
    if valid.sum() < 2:
        raise ValueError("Chưa đủ điểm để định giá các vị thế thực trong cửa sổ.")
    first = valid[valid].index[0]
    p, b = p.loc[first:], b.loc[first:]
    frame, valid = frame.loc[first:], valid.loc[first:]
    p, b = p / p.iloc[0] * 100, b / b.iloc[0] * 100
    pdd, bdd = p / p.cummax() - 1, b / b.cummax() - 1
    as_of = valid[valid].index[-1]
    payload = {
        "source": "alpaca",
        "feed": "iex",
        "interval": interval,
        "window_start": frame.index[0].isoformat(),
        "as_of": as_of.isoformat(),
        "stale": (pd.Timestamp(now) - as_of).total_seconds() > (120 if is_seconds else 300),
        "series": [
            {
                "date": day.isoformat(),
                "portfolio": finite(p.loc[day]),
                "benchmark": finite(b.loc[day]),
                "drawdown": finite(pdd.loc[day]),
                "benchmark_drawdown": finite(bdd.loc[day]),
            }
            for day in frame.index
        ],
        "assets": [
            {"date": day.isoformat(), "symbol": s, "price": finite(price)}
            for day, row in raw.loc[raw.index >= frame.index[0]].iterrows()
            for s, price in row.items()
            if s in primary
        ],
        "warnings": [
            "Giây không có giao dịch mới giữ giá đã biết tối đa 60 giây; phần thiếu để trống."
            if is_seconds
            else (
                "Giá đóng cửa phút raw; định giá theo số lượng và tiền mặt tại từng thời điểm."
                if snapshot.get("ledger_model")
                else "Giá đóng cửa phút điều chỉnh; phần thiếu để trống."
            ),
            "Biểu đồ chuẩn hóa 100 ở đầu cửa sổ; các thẻ chỉ số vẫn dùng kỳ phân tích ngày.",
        ],
    }

    # Value every source observation first: trades/cash flows inside a larger
    # bucket must still affect the closing value. Then sample whole rows.
    payload["series"] = sample_rows(payload["series"], interval)
    if len(payload["series"]) < 2:
        raise ValueError("Chưa đủ hai mốc thời gian; hãy tăng khoảng xem hoặc giảm độ chi tiết.")
    assets = payload["assets"]
    payload["assets"] = [
        point
        for symbol in dict.fromkeys(row["symbol"] for row in assets)
        for point in sample_rows([row for row in assets if row["symbol"] == symbol], interval)
    ]
    payload["window_seconds"] = seconds
    return payload


def historical_payload(result, interval):
    """Expose only chart data, leaving private analysis snapshots on the server."""
    snapshot = result["snapshot"]
    assets = [
        point
        for i, symbol in enumerate(snapshot["symbols"])
        for point in sample_rows(
            [
                {"date": day, "symbol": symbol, "price": finite(prices[i])}
                for day, prices in zip(snapshot["dates"], snapshot["prices"], strict=True)
            ],
            interval,
        )
    ]
    return {
        "source": "alpaca",
        "feed": "iex",
        "interval": interval,
        "series": sample_rows(result["series"], interval),
        "assets": assets,
        "stale": False,
        "warnings": [
            "Giá tài sản dùng giá lịch sử của kỳ phân tích; kỳ hiện tại có thể chưa kết thúc."
        ],
    }
