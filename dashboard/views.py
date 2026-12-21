"""Fixed charts and tables, with explicit units and missing-data handling."""

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app.chart_sampling import sample_rows
from dashboard.chart_colors import color_for
from dashboard.chart_controls import chart_control, time_controls
from dashboard.theme import PALETTE

LABELS = {
    "portfolio": "Danh mục",
    "benchmark": "Benchmark",
    "drawdown": "Drawdown danh mục",
    "benchmark_drawdown": "Drawdown benchmark",
    "volatility": "Biến động danh mục",
    "benchmark_volatility": "Biến động benchmark",
    "rolling_beta": "Beta 20 phiên",
    "ma_short": "MA ngắn",
    "ma_long": "MA dài",
    "strategy": "Chiến lược",
    "beta": "Beta",
    "alpha": "Alpha năm hóa",
    "relative_return": "Hiệu suất tương đối với SPY",
    "momentum_exposure": "Tương quan momentum SPY",
    "share": "Tỷ lệ mã MA ngắn > MA dài",
}
TABLE_LABELS = {
    "price": "Giá giao dịch (USD)",
    "as_of": "Thời điểm giao dịch (UTC)",
    "age_seconds": "Số giây từ giao dịch cuối",
    "symbol": "Mã",
    "weight": "Tỷ trọng",
    "beta": "Beta",
    "momentum": "Momentum 12–1",
    "period_return": "Lợi suất kỳ",
    "contribution": "Đóng góp lợi suất",
    "volatility": "Biến động năm hóa",
    "date": "Ngày",
    "state": "Trạng thái",
    "signal": "Phiếu MA (0/1)",
    "short_ma": "MA ngắn",
    "long_ma": "MA dài",
    "action": "Thao tác",
    "turnover": "Giá trị giao dịch (USD)",
    "cost": "Chi phí (USD)",
    "source": "Nguồn",
    "observations": "Số quan sát",
}


def fmt(value, percent=False):
    if value is None or pd.isna(value):
        return "—"
    return f"{value:.2%}" if percent else f"{value:,.2f}"


def metrics(values, specs):
    for column, (key, title, percent) in zip(st.columns(len(specs)), specs, strict=True):
        column.metric(title, fmt(values.get(key), percent))


def chart(fig, key):
    fig.update_layout(
        template="plotly_white",
        height=350,
        margin=dict(l=12, r=12, t=25, b=12),
        legend=dict(orientation="h", y=1.13, title=None),
        font=dict(family="geist, sans-serif", color="#64748b", size=12),
        paper_bgcolor="#ffffff",
        plot_bgcolor="#ffffff",
        hovermode="closest",
        hoverlabel=dict(bgcolor="#142337", font_color="#ffffff"),
        colorway=PALETTE,
    )
    fig.update_xaxes(showgrid=False, zeroline=False, linecolor="#e2e8f0")
    fig.update_yaxes(gridcolor="#edf0f4", zeroline=False, tickfont=dict(size=11))
    st.plotly_chart(fig, width="stretch", key=key)


def line(rows, fields, key, percent=False, title=None):
    if title:
        st.subheader(title)
    if key not in {"growth", "drawdown"}:
        interval, _ = time_controls(key, "Thời gian biểu đồ", history_only=True)
        rows = sample_rows(rows, interval)
    frame = pd.DataFrame(rows)
    if frame.empty or "date" not in frame:
        st.info("Chưa có dữ liệu cho biểu đồ này.")
        return
    fields = [field for field in fields if field in frame and frame[field].notna().any()]
    if not fields:
        st.info("Chưa đủ dữ liệu để tính chỉ số trong khoảng thời gian này.")
        return
    frame["date"] = pd.to_datetime(frame["date"])
    fig = px.line(
        frame.rename(columns=LABELS),
        x="date",
        y=[LABELS.get(f, f) for f in fields],
        color_discrete_sequence=PALETTE,
        labels={"date": "", "value": ""},
    )
    primary = st.session_state.get("active-chart-portfolio")
    benchmark = st.session_state.get("active-chart-benchmark")
    for trace in fig.data:
        if (
            trace.name in {LABELS[f] for f in ("portfolio", "drawdown", "volatility", "strategy")}
            and primary
        ):
            trace.line.color = color_for(primary)
        elif (
            trace.name
            in {LABELS[f] for f in ("benchmark", "benchmark_drawdown", "benchmark_volatility")}
            and benchmark
        ):
            trace.line.color = color_for(benchmark)
    fig.update_traces(connectgaps=False)
    if percent:
        fig.update_yaxes(tickformat=".1%")
    chart(fig, key)


def table(rows, key, percent_columns=()):
    frame = pd.DataFrame(rows)
    if frame.empty:
        st.info("Chưa có dữ liệu.")
        return
    shown = frame.copy()
    for name in percent_columns:
        if name in shown:
            shown[name] = shown[name].map(lambda x: fmt(x, True))
    st.dataframe(shown.round(4).rename(columns=TABLE_LABELS), width="stretch", hide_index=True)
    st.download_button(
        "Tải CSV",
        frame.to_csv(index=False).encode("utf-8-sig"),
        file_name=f"{key}.csv",
        mime="text/csv",
        key=f"csv-{key}",
    )


def portfolio(result, detail, chart_data=None, portfolio_id=None):
    st.subheader("Hiệu suất danh mục")
    metrics(
        result["metrics"],
        [
            ("total_return", "Lợi suất kỳ", True),
            ("annualized_return", "CAGR", True),
            ("excess_return", "Chênh lệch benchmark", True),
            ("sharpe_ratio", "Sharpe", False),
        ],
    )
    st.caption("Các thẻ chỉ số dùng kỳ phân tích chung với benchmark.")
    selected = (
        chart_control(
            chart_data, "growth", "Độ chi tiết hiệu suất danh mục", portfolio_ids=[portfolio_id]
        )
        if chart_data
        else None
    )
    chart_rows = (
        result["series"] if selected is None else selected.get(portfolio_id, {}).get("series", [])
    )
    line(chart_rows, ["portfolio", "benchmark"], "growth")
    if chart_data:
        asset_price_chart(chart_data, portfolio_id)
    left, right = st.columns([1, 2])
    with left:
        book = result.get("ledger")
        st.subheader("Phân bổ hiện tại" if book else "Phân bổ đầu kỳ")
        if book:
            rows = [
                {"symbol": row["symbol"], "weight": row["weight"] or 0}
                for row in book["positions"]
                if row["quantity"] > 0
            ]
            cash = (
                book["cash"] / book["portfolio_value"]
                if book["portfolio_value"] and book["portfolio_value"] > 0
                else 0
            )
        else:
            rows = [
                {"symbol": a["symbol"], "weight": float(a["weight"])}
                for a in detail["latest_version"]["allocations"]
            ]
            cash = max(0, 1 - sum(row["weight"] for row in rows))
        if cash > 1e-9:
            rows.append({"symbol": "Tiền mặt USD", "weight": cash})
        chart(
            px.pie(
                pd.DataFrame(rows, columns=["symbol", "weight"]),
                names="symbol",
                values="weight",
                hole=0.65,
                color_discrete_sequence=PALETTE,
            ),
            "allocation",
        )
    with right:
        if result.get("ledger"):
            from dashboard.transactions import COLUMNS

            st.subheader("Vị thế, giá vốn và lãi/lỗ")
            table(pd.DataFrame(result["ledger"]["positions"]).rename(columns=COLUMNS), "positions")
        else:
            st.subheader("Hiệu suất từng tài sản")
            table(
                result["factors"], "assets", ("weight", "period_return", "volatility", "momentum")
            )
    st.caption(
        (
            "Bảng vị thế và biểu đồ tròn phản ánh sổ giao dịch tại thời điểm định giá. "
            if result.get("ledger")
            else "Tỷ trọng trong bảng tài sản là tỷ trọng cuối kỳ; biểu đồ tròn là phân bổ đầu kỳ. "
        )
        + (
            "Tiền mặt không sinh lãi, đơn vị USD. Sổ ghi nhận không gửi lệnh đến sàn."
            if result.get("ledger")
            else "Tiền mặt không sinh lãi. Đây là danh mục mô phỏng, đơn vị USD."
        )
    )


def asset_price_chart(chart_data, portfolio_id):
    st.subheader("Giá tài sản")
    selected = chart_control(chart_data, "asset-price", "Thời gian giá tài sản", [portfolio_id])
    rows = (selected or {}).get(portfolio_id, {}).get("assets", [])
    if not rows:
        st.info("Chưa có dữ liệu giá tài sản ở độ chi tiết đã chọn.")
        return
    frame = pd.DataFrame(rows)
    symbol = st.selectbox("Tài sản xem giá", list(frame.symbol.unique()), key="asset-price-chart")
    fig = px.line(
        frame.loc[frame.symbol == symbol],
        x="date",
        y="price",
        labels={"date": "", "price": f"{symbol} · USD"},
    )
    fig.update_traces(connectgaps=False)
    chart(fig, "asset-intraday-price")


def risk(result, chart_data=None, portfolio_id=None):
    metrics(
        result["metrics"],
        [
            ("annualized_volatility", "Biến động năm hóa", True),
            ("max_drawdown", "Sụt giảm lớn nhất", True),
            ("beta", "Beta với benchmark", False),
            ("sharpe_ratio", "Sharpe", False),
        ],
    )
    st.subheader("Sụt giảm từ đỉnh")
    selected = (
        chart_control(
            chart_data, "drawdown", "Độ chi tiết drawdown danh mục", portfolio_ids=[portfolio_id]
        )
        if chart_data
        else None
    )
    chart_rows = (
        result["series"] if selected is None else selected.get(portfolio_id, {}).get("series", [])
    )
    line(chart_rows, ["drawdown", "benchmark_drawdown"], "drawdown", True)
    left, right = st.columns(2)
    with left:
        line(
            result["series"],
            ["volatility", "benchmark_volatility"],
            "volatility",
            True,
            "Biến động cuốn chiếu 20 phiên",
        )
    with right:
        line(result["series"], ["rolling_beta"], "rolling-beta", title="Beta cuốn chiếu 20 phiên")
    left, right = st.columns(2)
    with left:
        st.subheader("Tương quan lợi suất tài sản")
        corr = result["correlation"]
        chart(
            go.Figure(
                go.Heatmap(
                    z=corr["matrix"],
                    x=corr["symbols"],
                    y=corr["symbols"],
                    zmin=-1,
                    zmax=1,
                    colorscale="RdBu",
                    reversescale=True,
                )
            ),
            "corr",
        )
    with right:
        st.subheader("Phân phối lợi suất ngày")
        histogram = pd.DataFrame(result["return_distribution"])
        if histogram.empty:
            st.info("Chưa đủ lợi suất ngày để vẽ phân phối.")
            return
        fig = px.bar(
            histogram,
            x="return",
            y="count",
            labels={"return": "Lợi suất ngày", "count": "Số phiên"},
        )
        fig.update_xaxes(tickformat=".1%")
        chart(fig, "histogram")
    weights = [a["weight"] for a in result["factors"]]
    if weights and max(weights) > 0.4:
        st.warning(
            f"Tập trung danh mục: tài sản lớn nhất chiếm {max(weights):.1%} giá trị cuối kỳ."
        )
    st.caption(
        "Beta đo độ nhạy với benchmark đã chọn; tương quan không đo toàn bộ rủi ro. "
        "Các chỉ số năm hóa dùng 252 phiên/năm."
    )


def signals(result):
    signals = result["signals"]
    state = {"BULLISH": "Xu hướng tăng", "BEARISH": "Xu hướng giảm", "NEUTRAL": "Trung tính"}
    st.subheader(f"Trạng thái danh mục: {state[signals['current']]}")
    st.caption(
        f"Quy tắc MA {signals['short_window']}/{signals['long_window']} phiên. "
        "Tín hiệu mô tả xu hướng quá khứ, không phải lệnh giao dịch."
    )
    line(
        result["series"],
        ["portfolio", "ma_short", "ma_long"],
        "signal-ma",
        title="Giá trị chuẩn hóa và đường trung bình",
    )
    left, right = st.columns([2, 1])
    with left:
        st.subheader("Tín hiệu từng tài sản")
        rows = [
            dict(
                row,
                state=(
                    "Chưa đủ dữ liệu"
                    if row["signal"] is None
                    else "MA ngắn > MA dài"
                    if row["signal"]
                    else "MA ngắn ≤ MA dài"
                ),
            )
            for row in signals["asset_signals"]
        ]
        table(rows, "asset-signals")
    with right:
        st.subheader("Lịch sử đổi trạng thái")
        table(signals["history"], "signal-history")
    line(signals["series"], ["share"], "signal-share", True, "Độ rộng tín hiệu")


def factors(result, research):
    metrics(
        result["metrics"],
        [
            ("beta", "Beta với benchmark", False),
            ("capm_alpha", "CAPM alpha năm hóa", True),
        ],
    )
    rows = pd.DataFrame(result["factors"])
    if rows.empty:
        st.info("Danh mục đang giữ tiền mặt, chưa có tài sản để phân tích yếu tố.")
        return
    left, right = st.columns(2)
    with left:
        st.subheader("Độ nhạy từng tài sản với benchmark")
        chart(px.bar(rows, x="symbol", y="beta", labels={"symbol": "", "beta": "Beta"}), "beta-bar")
    with right:
        st.subheader("Momentum 12–1 tháng")
        if rows["momentum"].notna().any():
            fig = px.bar(
                rows, x="symbol", y="momentum", labels={"symbol": "", "momentum": "Lợi suất"}
            )
            fig.update_yaxes(tickformat=".1%")
            chart(fig, "momentum-bar")
        else:
            st.info("Cần tối thiểu 253 phiên giá để tính momentum 12–1 tháng.")
    st.caption(
        "Beta và CAPM alpha ở trên dùng benchmark đã chọn. "
        "Các proxy mở rộng dưới đây sử dụng SPY/QQQ/IWM/VIX riêng biệt."
    )
    if research is None:
        st.info("Proxy yếu tố chưa sẵn sàng. Dashboard sẽ tự thử cập nhật lại.")
        return
    for warning in research["warnings"]:
        st.info(warning)
    st.subheader("Độ nhạy theo proxy thị trường")
    table(research["factors"], "proxy-factors")
    line(research["rolling"], ["beta"], "factor-beta", title="Beta với SPY · 20 phiên")
    line(
        research["rolling"],
        ["alpha", "relative_return"],
        "factor-alpha",
        True,
        "Alpha năm hóa và hiệu suất tương đối với SPY",
    )
    heat = research["beta_heatmap"]
    if heat["dates"]:
        st.subheader("Beta từng tài sản với SPY · 60 phiên")
        chart(
            go.Figure(
                go.Heatmap(
                    z=heat["values"], x=heat["dates"], y=heat["symbols"], colorscale="RdBu", zmid=1
                )
            ),
            "factor-heatmap",
        )
    with st.expander("Nguồn dữ liệu và phương pháp mở rộng"):
        st.write(research["sources"])
        st.write(research["methodology"])


def backtest(result):
    metrics(
        result["metrics"],
        [
            ("total_return", "Lợi suất chiến lược", True),
            ("max_drawdown", "Sụt giảm lớn nhất", True),
            ("sharpe_ratio", "Sharpe", False),
            ("total_cost", "Tổng phí & trượt giá (USD)", False),
        ],
    )
    line(
        result["series"],
        ["strategy", "benchmark"],
        "backtest-growth",
        title="Giá trị mô phỏng (USD)",
    )
    line(result["series"], ["drawdown"], "backtest-drawdown", True, "Sụt giảm chiến lược")
    st.subheader("Giao dịch giả lập")
    table(result["trades"], "backtest-trades")
    with st.expander("Giả định kiểm thử"):
        for text in result["assumptions"].values():
            st.write(text)


def comparison(results, details, benchmark_name, chart_data=None):
    st.subheader("So sánh các danh mục")
    selected = (
        chart_control(chart_data, "comparison-growth", "Độ chi tiết so sánh hiệu suất")
        if chart_data
        else None
    )
    chart_series = None if selected is None else {p: item["series"] for p, item in selected.items()}
    rows, curves, colors = [], {}, {}
    names = [details[p]["name"] for p in results]
    for i, (portfolio_id, result) in enumerate(results.items()):
        name = details[portfolio_id]["name"]
        label = name if names.count(name) == 1 else f"{name} ({i + 1})"
        colors[label] = color_for(portfolio_id)
        metrics = result["metrics"]
        rows.append(
            {
                "Danh mục": label,
                "Lợi suất kỳ": fmt(metrics["total_return"], True),
                "Chênh lệch benchmark": fmt(metrics["excess_return"], True),
                "Biến động năm hóa": fmt(metrics["annualized_volatility"], True),
                "Max drawdown": fmt(metrics["max_drawdown"], True),
                "Sharpe": metrics["sharpe_ratio"],
                "Beta": metrics["beta"],
                "Định giá": "Tạm tính theo giao dịch mới"
                if result["metadata"].get("provisional")
                else "Giá lịch sử",
                "Từ phiên": result["metadata"]["first_date"],
            }
        )
        points = result["series"] if chart_series is None else chart_series.get(portfolio_id, [])
        if not points:
            continue
        frame = pd.DataFrame(points).set_index("date")
        curves[label] = frame["portfolio"]
    first_points = (
        next(iter(results.values()))["series"]
        if chart_series is None
        else next(iter(chart_series.values()), [])
    )
    if not curves or not first_points:
        table(rows, "portfolio-comparison")
        st.info("Chưa có dữ liệu cho độ chi tiết đã chọn.")
        return
    first = pd.DataFrame(first_points).set_index("date")
    benchmark_label = f"Benchmark · {benchmark_name}"
    curves[benchmark_label] = first["benchmark"]
    colors[benchmark_label] = color_for(st.session_state.get("active-chart-benchmark", "benchmark"))
    table(rows, "portfolio-comparison")
    aligned = pd.concat(curves, axis=1, join="inner")
    shared = aligned.dropna()
    if not shared.empty:
        aligned = aligned.loc[shared.index[0] :]
    else:
        aligned = aligned.iloc[:0]
    if len(aligned) > 1:
        # Same initial date and scale for every visible line, even with missing sessions.
        aligned = aligned / aligned.iloc[0] * 100
        aligned.index = pd.to_datetime(aligned.index)
        fig = px.line(
            aligned,
            labels={"date": "", "value": "Giá trị chuẩn hóa (100)"},
            color_discrete_map=colors,
        )
        fig.update_traces(connectgaps=False)
        chart(fig, "comparison-growth")
        st.caption(
            f"Biểu đồ cùng gốc 100 từ {aligned.index[0]:%d/%m/%Y}. "
            "Bảng ghi rõ đầu kỳ tính chỉ số; phiên hiện tại chưa chốt là tạm tính."
        )
    else:
        st.info("Chưa có đủ phiên giao nhau để vẽ so sánh.")


def compare_risk(results, details, chart_data=None):
    st.subheader("So sánh rủi ro")
    selected = (
        chart_control(chart_data, "comparison-risk", "Độ chi tiết so sánh drawdown")
        if chart_data
        else None
    )
    chart_series = None if selected is None else {p: item["series"] for p, item in selected.items()}
    frames, colors = [], {}
    names = [details[p]["name"] for p in results]
    for i, (p, result) in enumerate(results.items()):
        points = result["series"] if chart_series is None else chart_series.get(p, [])
        if not points:
            continue
        frame = pd.DataFrame(points)[["date", "drawdown"]]
        name = details[p]["name"]
        label = name if names.count(name) == 1 else f"{name} ({i + 1})"
        frame["Danh mục"] = label
        colors[label] = color_for(p)
        frames.append(frame)
    if not frames:
        st.info("Chưa có dữ liệu drawdown ở độ chi tiết đã chọn.")
        return
    frame = pd.concat(frames, ignore_index=True)
    fig = px.line(
        frame,
        x="date",
        y="drawdown",
        color="Danh mục",
        labels={"date": "", "drawdown": "Sụt giảm từ đỉnh"},
        color_discrete_map=colors,
    )
    fig.update_yaxes(tickformat=".1%")
    fig.update_traces(connectgaps=False)
    chart(fig, "comparison-risk")
