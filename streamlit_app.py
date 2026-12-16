"""Run: streamlit run streamlit_app.py. All analysis is requested from FastAPI."""

import os
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from time import monotonic
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from dashboard import views
from dashboard.chart_controls import ChartData
from dashboard.client import APIClient, APIError, load_portfolios
from dashboard.refresh import analysis_for
from dashboard.transactions import transaction_editor

st.set_page_config(page_title="doFiin · Phân tích danh mục", page_icon="📊", layout="wide")
st.title("Danh mục đầu tư")
st.caption("doFiin · Theo dõi, so sánh và quản trị các danh mục trên cùng một dashboard")


def clear_analysis():
    for key in (
        "analysis",
        "analysis_context",
        "backtest_result",
        "research",
        "optimization",
        "research_run_id",
        "research_attempt",
        "research_as_of",
    ):
        st.session_state.pop(key, None)


def allocations_payload(frame):
    rows = []
    for _, row in frame.iterrows():
        try:
            weight = Decimal(str(row["Tỷ trọng (%)"])) / 100
        except InvalidOperation as error:
            raise APIError("Tỷ trọng phải là số hợp lệ.") from error
        if not weight.is_finite() or weight < 0 or weight > 1:
            raise APIError("Mỗi tỷ trọng phải nằm trong khoảng 0–100%.")
        if weight:
            rows.append(
                {
                    "instrument_id": row["id"],
                    "weight": format(weight.quantize(Decimal("0.0000000001")), "f"),
                }
            )
    if not rows or sum(Decimal(row["weight"]) for row in rows) > 1:
        raise APIError("Cần ít nhất một tài sản; tổng tỷ trọng không được vượt quá 100%.")
    if len(rows) > 12:
        raise APIError("Tối đa 12 tài sản cho mỗi danh mục phân tích.")
    return rows


@st.fragment(run_every="5s")
def draft_quotes(api, instrument_ids):
    if not instrument_ids:
        return
    try:
        data = api.request("POST", "dashboard/asset-quotes", {"instrument_ids": instrument_ids})
        st.caption(
            "Giá giao dịch từ Alpaca IEX · tự cập nhật mỗi 5 giây · có thời điểm giao dịch thực"
        )
        rows = [
            {
                "symbol": i["symbol"],
                "Tên": i["name"],
                "Sàn": i["exchange"],
                "price": i["price"],
                "as_of": i["as_of"],
                "Trạng thái": "Chưa có giá"
                if i["price"] is None
                else "Giao dịch cuối đã cũ"
                if i["stale"]
                else "Giao dịch mới",
            }
            for i in data["items"]
        ]
        st.dataframe(
            pd.DataFrame(rows).rename(columns=views.TABLE_LABELS), hide_index=True, width="stretch"
        )
    except APIError as error:
        st.warning(f"Chưa lấy được giá từ Alpaca: {error}")


def portfolio_editor(api, detail=None):
    profiles = load_portfolios(api)
    creating = not profiles or st.session_state.get("creating_portfolio", False)
    label = (
        "Tạo danh mục mới" if creating else "Quản lý danh mục · tỷ trọng, vốn và lịch sử phiên bản"
    )
    with st.expander(label, expanded=creating):
        if not creating:
            names = {p["id"]: p["name"] for p in profiles}
            managed = st.selectbox(
                "Danh mục cần chỉnh sửa",
                list(names),
                index=list(names).index(detail["id"]),
                format_func=lambda p: names[p],
            )
            if managed != detail["id"]:
                detail = api.request("GET", f"portfolios/{managed}")
        version = (
            detail["latest_version"]
            if detail and not creating
            else {
                "allocations": [],
                "transactions": [],
                "initial_capital": "10000",
                "purchase_date": None,
            }
        )
        cash_start = False
        if creating:
            cash_start = (
                st.radio(
                    "Khởi tạo danh mục",
                    ["Sổ giao dịch (tiền mặt)", "Phân bổ mô hình"],
                    key="portfolio-start-mode",
                )
                == "Sổ giao dịch (tiền mặt)"
            )
            if cash_start:
                st.info(
                    "Danh mục bắt đầu bằng tiền mặt. Sau khi tạo, ghi từng lần mua/bán tại Sổ giao dịch."
                )
        if cash_start:
            selected = []
            context = "new-cash"
            frame = pd.DataFrame(columns=["id", "Mã", "Tỷ trọng (%)"])
        else:
            current = {a["instrument_id"]: float(a["weight"]) * 100 for a in version["allocations"]}
            # This catalog contains only provider search results and existing user allocations.
            catalog = st.session_state.setdefault("asset_catalog", {})
            for allocation in version["allocations"]:
                catalog.setdefault(
                    allocation["instrument_id"],
                    {
                        "id": allocation["instrument_id"],
                        "symbol": allocation["symbol"],
                        "name": allocation["symbol"],
                    },
                )
            query = st.text_input(
                "Tìm mã hoặc tên tài sản trên Alpaca",
                key="asset-search",
                placeholder="Nhập mã hoặc tên công ty",
            )
            if query.strip():
                try:
                    page = api.request(
                        "GET",
                        "instruments/alpaca?" + urlencode({"query": query.strip(), "limit": 20}),
                    )
                    catalog.update({i["id"]: i for i in page["items"]})
                    st.caption(
                        f"Đã xác minh IEX: {page['checked_at']} · {len(page['items'])} kết quả"
                    )
                    if not page["items"]:
                        st.info(
                            "Không tìm thấy tài sản có dữ liệu IEX phù hợp. Hãy thử mã/tên khác."
                        )
                    if page["next_offset"] is not None:
                        st.caption("Còn kết quả khác; nhập mã/tên cụ thể hơn để thu hẹp tìm kiếm.")
                except APIError as error:
                    st.warning(f"Không tìm được tài sản từ Alpaca: {error}")
            else:
                st.caption("Tìm kiếm trực tiếp trên Alpaca. Không sử dụng danh sách mã mẫu.")
            context = "new" if creating else f"{detail['id']}-{detail['current_version']}"
            selected = st.multiselect(
                "Tài sản trong danh mục",
                list(catalog),
                default=list(current),
                max_selections=12,
                key=f"assets-{context}",
                format_func=lambda i: f"{catalog[i]['symbol']} · {catalog[i]['name']}",
            )
            draft_quotes(api, selected)
            frame = pd.DataFrame(
                [
                    {"id": i, "Mã": catalog[i]["symbol"], "Tỷ trọng (%)": current.get(i, 0.0)}
                    for i in selected
                ],
                columns=["id", "Mã", "Tỷ trọng (%)"],
            )
            st.caption(
                "Chọn tài sản, nhập tỷ trọng và vốn của bạn. Phần chưa phân bổ giữ tiền mặt USD."
            )
        with st.form(f"edit-{context}-{'-'.join(selected)}"):
            name = st.text_input(
                "Tên danh mục", value="" if creating else detail["name"] + " · bản sao"
            )
            capital = st.number_input(
                "Vốn khởi điểm (USD)",
                min_value=1.0,
                max_value=1e9,
                value=float(version["initial_capital"]),
            )
            purchase = st.date_input(
                "Ngày khởi tạo (New York)" if cash_start else "Ngày bắt đầu nắm giữ",
                value=date.fromisoformat(version["purchase_date"])
                if version["purchase_date"]
                else datetime.now(ZoneInfo("America/New_York")).date()
                if cash_start
                else date.today() - timedelta(days=365),
                min_value=date(2018, 1, 1),
                max_value=date.today(),
            )
            edited = frame
            if not cash_start:
                edited = st.data_editor(
                    frame,
                    hide_index=True,
                    width="stretch",
                    column_config={
                        "id": None,
                        "Tỷ trọng (%)": st.column_config.NumberColumn(
                            min_value=0.0, max_value=100.0, step=1.0
                        ),
                    },
                    disabled=["id", "Mã"],
                )
            save = st.form_submit_button(
                "Lưu phiên bản mới",
                disabled=creating
                or not selected
                or not version["allocations"]
                or bool(version["transactions"]),
            )
            create = st.form_submit_button(
                "Tạo danh mục mới", disabled=not cash_start and not selected
            )
        if version["transactions"]:
            st.info(
                "Danh mục đang có giao dịch. Ghi mua/bán tại Sổ giao dịch thay vì sửa phân bổ đầu kỳ."
            )
        if save or create:
            payload = {
                "allocations": [] if cash_start else allocations_payload(edited),
                "purchase_date": purchase.isoformat(),
                "initial_capital": str(capital),
            }
            if create:
                api.request(
                    "POST", "portfolios", dict(payload, name=name, start_in_cash=cash_start)
                )
            else:
                api.request(
                    "PUT",
                    f"portfolios/{detail['id']}/configuration",
                    dict(payload, expected_version=detail["current_version"]),
                )
            clear_analysis()
            st.session_state.creating_portfolio = False
            st.session_state["notice"] = (
                "Đã lưu danh mục từ tài sản xác minh trên Alpaca. Dashboard tự cập nhật."
            )
            st.rerun()
        if profiles and creating:
            if st.button("Hủy tạo danh mục"):
                st.session_state.creating_portfolio = False
                st.rerun()
        if detail and not creating and st.button("Xem lịch sử phiên bản", key="versions"):
            versions = api.request("GET", f"portfolios/{detail['id']}/versions")
            st.dataframe(pd.DataFrame(versions), hide_index=True, width="stretch")


def main():
    if "api" not in st.session_state:
        st.session_state.api = APIClient(os.getenv("DOFIIN_API_URL", "http://127.0.0.1:8000"))
    api = st.session_state.api
    profiles = load_portfolios(api)
    profiles.sort(key=lambda p: (p.get("profile_role") == "benchmark", p["name"]))
    by_id = {p["id"]: p for p in profiles}
    if len(profiles) < 2:
        if profiles and st.button("＋ Tạo danh mục"):
            st.session_state.creating_portfolio = True
        detail = api.request("GET", f"portfolios/{profiles[0]['id']}") if profiles else None
        portfolio_editor(api, detail)
        if detail:
            transaction_editor(api, detail, clear_analysis)
        st.info(
            "Tạo ít nhất hai danh mục để so sánh; chọn một danh mục làm benchmark. Không tự tạo phân bổ mẫu."
        )
        return
    with st.sidebar:
        st.header("Bộ lọc phân tích")
        st.caption("Alpaca IEX · USD · Tự cập nhật mỗi 5 giây")
        start = st.date_input(
            "Từ ngày",
            value=date.today() - timedelta(days=365),
            min_value=date(2018, 1, 1),
            max_value=date.today(),
        )
        end = st.date_input(
            "Đến ngày", value=date.today(), min_value=date(2018, 1, 1), max_value=date.today()
        )
        with st.expander("Tham số tính toán"):
            rf = st.number_input(
                "Lãi suất phi rủi ro (%/năm)", min_value=0.0, max_value=20.0, value=2.0
            )
            short = st.number_input("MA ngắn (phiên)", min_value=2, max_value=100, value=20)
            long = st.number_input("MA dài (phiên)", min_value=3, max_value=250, value=50)
        st.caption(
            "Giá và chỉ số cập nhật theo giao dịch IEX. Phiên chưa đóng là số liệu tạm tính. "
            "Lịch sử được đồng bộ tự động mỗi 5 phút; backtest là kiểm thử theo giả định."
        )
    benchmark_options = list(by_id)
    benchmark_default = next(
        (i for i, p in enumerate(profiles) if p.get("profile_role") == "benchmark"), 0
    )
    benchmark_col, create_col = st.columns([3, 1], vertical_alignment="bottom")
    benchmark = benchmark_col.selectbox(
        "Mốc so sánh (benchmark)",
        benchmark_options,
        index=benchmark_default,
        format_func=lambda p: by_id[p]["name"],
        key="benchmark-profile",
    )
    if create_col.button("＋ Tạo danh mục"):
        st.session_state.creating_portfolio = True
    options = [p for p in by_id if p != benchmark]
    selection_key = "comparison-profiles"
    if selection_key not in st.session_state:
        st.session_state[selection_key] = options[:2]
    else:
        valid_selection = [p for p in st.session_state[selection_key] if p in options]
        if valid_selection != st.session_state[selection_key]:
            st.session_state[selection_key] = valid_selection
    comparison_col, focus_col = st.columns([2, 1])
    selected = comparison_col.multiselect(
        "Danh mục so sánh",
        options,
        format_func=lambda p: by_id[p]["name"],
        key=selection_key,
        help="Mặc định chọn 2 danh mục nếu có đủ. Thêm/bớt tùy ý; benchmark được chọn riêng.",
    )
    focus = focus_col.selectbox(
        "Danh mục xem chi tiết",
        selected or list(by_id),
        format_func=lambda p: by_id[p]["name"],
        key="focused-profile",
    )
    detail = api.request("GET", f"portfolios/{focus}")
    portfolio_editor(api, detail)
    transaction_editor(api, detail, clear_analysis)
    if notice := st.session_state.pop("notice", None):
        st.success(notice)
    if not selected:
        st.info(
            "Chọn một hoặc nhiều danh mục ở trên để so sánh. Bạn có thể tạo danh mục trong phần quản lý."
        )
        return
    render_dashboard(api, selected, benchmark, focus, start, end, rf / 100, short, long)


@st.fragment(run_every="5s")
def render_dashboard(api, selected, benchmark, focus, start, end, rf, short, long):
    try:
        with st.container():
            render_analysis(api, selected, benchmark, focus, start, end, rf, short, long)
    except APIError as error:
        st.error(str(error))


def render_analysis(api, selected, benchmark, focus, start, end, rf, short, long):
    details = {
        p: api.request("GET", f"portfolios/{p}") for p in dict.fromkeys([*selected, benchmark])
    }
    benchmark_detail = details[benchmark]
    purchase_dates = [
        date.fromisoformat(d["latest_version"]["purchase_date"])
        for d in details.values()
        if d["latest_version"]["purchase_date"]
    ]
    common_start = max([start, *purchase_dates])
    if common_start > end or short >= long:
        st.warning("Chọn ngày kết thúc sau ngày bắt đầu chung và MA ngắn nhỏ hơn MA dài.")
        return
    st.caption(
        f"Kỳ so sánh chung: {common_start:%d/%m/%Y} – {end:%d/%m/%Y} · "
        f"{len(selected)} danh mục + benchmark · Tự cập nhật"
    )
    cache = st.session_state.setdefault("analysis_cache", {})
    outputs = {}
    for portfolio_id in selected:
        payload = {
            "portfolio_version_id": details[portfolio_id]["latest_version"]["id"],
            "benchmark_portfolio_id": benchmark,
            "source": "alpaca",
            "start_date": common_start.isoformat(),
            "end_date": end.isoformat(),
            "risk_free_rate": rf,
            "short_window": short,
            "long_window": long,
        }
        try:
            output, error = analysis_for(api, cache, payload, benchmark_detail["current_version"])
            outputs[portfolio_id] = output
            if error:
                st.warning(
                    f"{details[portfolio_id]['name']}: chưa đồng bộ lịch sử mới. "
                    f"Đang giữ lần tải {output['created_at']}. {error}"
                )
        except APIError as error:
            st.error(f"{details[portfolio_id]['name']}: {error}")
    if not outputs:
        return
    live = api.request("POST", "dashboard/live", {"run_ids": [o["id"] for o in outputs.values()]})
    marked = {row["id"]: row for row in live["results"]}
    results = {p: marked[o["id"]]["result"] for p, o in outputs.items()}
    for warning in live["warnings"]:
        st.warning(warning)
    fresh = any(row["marked"] for row in live["results"])
    checked = datetime.fromisoformat(live["checked_at"]).astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))
    st.caption(
        (
            "● Có giao dịch mới · Chỉ số phiên hiện tại tạm tính"
            if fresh
            else "Chưa có giao dịch IEX mới đủ gần · Đang hiển thị dữ liệu lịch sử"
        )
        + f" · {checked:%H:%M:%S} (VN)"
    )
    if live["quotes"]:
        with st.expander("Giá mới nhất và thời điểm giao dịch từng mã"):
            views.table(live["quotes"], "latest-quotes")
    focus = focus if focus in outputs else next(iter(outputs))
    detail, output, result = details[focus], outputs[focus], results[focus]
    context = (
        focus,
        benchmark,
        detail["current_version"],
        benchmark_detail["current_version"],
        start.isoformat(),
        end.isoformat(),
        rf,
        short,
        long,
    )
    if st.session_state.get("analysis_context") != context:
        clear_analysis()
        st.session_state.analysis_context = context
    st.session_state.analysis = output
    metadata = result["metadata"]
    st.caption(
        f"Chi tiết: {detail['name']} · phiên bản {detail['current_version']} · "
        f"Lịch sử Alpaca đến {metadata['last_date']} · {metadata['observations']} quan sát"
    )
    if metadata.get("partial_quotes"):
        st.warning(
            "Một số mã chưa có giao dịch mới: định giá tạm tính dùng giá tham chiếu cho các mã còn lại."
        )
    for warning in metadata["warnings"]:
        st.warning(warning)
    chart_data = ChartData(api, outputs)
    tabs = st.tabs(["Danh mục", "Rủi ro", "Tín hiệu", "Kiểm thử", "Yếu tố"])
    with tabs[0]:
        views.comparison(results, details, benchmark_detail["name"], chart_data)
        views.portfolio(result, detail, chart_data, focus)
        with st.expander("Phương pháp và tải chuỗi phân tích"):
            st.write(metadata["methodology"])
            views.table(result["series"], "analysis-series")
    with tabs[1]:
        views.compare_risk(results, details, chart_data)
        views.risk(result, chart_data, focus)
    with tabs[2]:
        views.table(
            [
                {"Danh mục": details[p]["name"], "Trạng thái": r["signals"]["current"]}
                for p, r in results.items()
            ],
            "signals-comparison",
        )
        views.signals(result)
    with tabs[3]:
        st.subheader("Kiểm thử chiến lược trên dữ liệu quá khứ")
        with st.form("backtest"):
            strategy = st.selectbox(
                "Chiến lược",
                ["BUY_AND_HOLD", "MA_CROSSOVER"],
                format_func={"BUY_AND_HOLD": "Mua và nắm giữ", "MA_CROSSOVER": "Giao cắt MA"}.get,
            )
            cols = st.columns(3)
            capital = cols[0].number_input(
                "Vốn kiểm thử (USD)",
                min_value=1.0,
                max_value=1e9,
                value=float(detail["latest_version"]["initial_capital"]),
            )
            fee = cols[1].number_input("Phí (bps)", min_value=0.0, max_value=100.0, value=10.0)
            slippage = cols[2].number_input(
                "Trượt giá (bps)", min_value=0.0, max_value=100.0, value=5.0
            )
            rebalance = st.selectbox(
                "Tái cân bằng",
                ["NONE", "MONTHLY"],
                format_func={"NONE": "Không", "MONTHLY": "Hàng tháng"}.get,
            )
            submitted = st.form_submit_button("Chạy kiểm thử", type="primary")
        st.caption(
            "Với danh mục có sổ giao dịch, backtest là giả lập theo phân bổ hiện tại, không phải lịch sử mua/bán đã ghi. "
            "1 bps = 0,01%. MA dùng cửa sổ của lần phân tích; tín hiệu được lùi một phiên "
            "trước khớp lệnh. Kết quả dựa trên phân bổ đầu kỳ, không phát lại sổ giao dịch."
        )
        if submitted:
            with st.spinner("Đang kiểm thử…"):
                st.session_state.backtest_result = api.request(
                    "POST",
                    "backtest-runs",
                    {
                        "analysis_run_id": output["id"],
                        "strategy": strategy,
                        "initial_capital": capital,
                        "fee_bps": fee,
                        "slippage_bps": slippage,
                        "rebalance_frequency": rebalance,
                    },
                )
        if saved := st.session_state.get("backtest_result"):
            st.caption(
                f"Kiểm thử đã chạy lúc {saved['created_at']}; đây là kết quả theo giả định đã chọn."
            )
            st.caption(
                f"Kết quả đã chạy: {saved['parameters']['strategy']} · "
                f"phí {saved['parameters']['fee_bps']} bps · "
                f"trượt giá {saved['parameters']['slippage_bps']} bps · "
                f"tái cân bằng {saved['parameters']['rebalance_frequency']}"
            )
            views.backtest(saved["result"])
        with st.expander("Thử phân bổ Max Sharpe"):
            with st.form("optimize"):
                cap = st.slider("Tỷ trọng tối đa mỗi mã (%)", 10, 100, 80, step=5)
                optimize = st.form_submit_button("Tính phương án phân bổ")
            if optimize:
                st.session_state.optimization = api.request(
                    "POST", f"analysis-runs/{output['id']}/optimize", {"max_weight": cap / 100}
                )
            if proposal := st.session_state.get("optimization"):
                st.info(proposal["warning"])
                views.table(
                    [dict(row, weight=float(row["weight"])) for row in proposal["weights"]],
                    "optimized-weights",
                    ("weight",),
                )
                st.caption(
                    "Phương án chỉ để xem trước. Để áp dụng, nhập tỷ trọng tại Quản lý danh mục "
                    "và lưu phiên bản mới. Ước lượng cùng mẫu, chưa kiểm định ngoài mẫu."
                )
    with tabs[4]:
        views.table(
            [
                {
                    "Danh mục": details[p]["name"],
                    "beta": r["metrics"]["beta"],
                    "CAPM alpha": views.fmt(r["metrics"]["capm_alpha"], True),
                }
                for p, r in results.items()
            ],
            "factors-comparison",
        )
        last_attempt = st.session_state.get("research_attempt", (None, 0))
        if (
            result["factors"]
            and st.session_state.get("research_run_id") != output["id"]
            and (last_attempt[0] != output["id"] or monotonic() - last_attempt[1] >= 30)
        ):
            st.session_state.research_attempt = (output["id"], monotonic())
            try:
                st.session_state.research = api.request(
                    "POST", f"analysis-runs/{output['id']}/research"
                )
                st.session_state.research_run_id = output["id"]
                st.session_state.research_as_of = output["created_at"]
            except APIError as error:
                st.warning(f"Chưa cập nhật được proxy yếu tố: {error}")
        st.caption(
            f"Proxy mở rộng · snapshot lịch sử: {st.session_state.get('research_as_of', 'chưa có')}. "
            "Beta/alpha với benchmark ở đầu tab được cập nhật theo giá mới; "
            "proxy và momentum 12–1 dùng lịch sử theo phiên."
        )
        views.factors(result, st.session_state.get("research") if result["factors"] else None)


try:
    main()
except APIError as error:
    st.error(str(error))
