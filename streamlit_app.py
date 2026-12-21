"""Run: streamlit run streamlit_app.py. All analysis is requested from FastAPI."""

import os
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from time import monotonic
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from dashboard import views
from dashboard.asset_search import asset_search
from dashboard.chart_colors import color_controls
from dashboard.chart_controls import ChartData
from dashboard.client import APIClient, APIError, load_portfolios
from dashboard.refresh import analysis_for
from dashboard.theme import apply_theme, masthead, sidebar_brand
from dashboard.transactions import transaction_editor

st.set_page_config(page_title="doFiin · Phân tích danh mục", page_icon="📊", layout="wide")
apply_theme()
masthead()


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


def portfolio_editor(api, detail=None, *, creating=False):
    profiles = load_portfolios(api)
    creating = creating or not profiles
    label = (
        "Tạo danh mục mới" if creating else "Quản lý danh mục · tỷ trọng, vốn và lịch sử phiên bản"
    )
    with st.container() if creating else st.expander(label):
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
            context = "new" if creating else f"{detail['id']}-{detail['current_version']}"
            assets_key = f"assets-{context}"

            def add_asset(instrument_id):
                chosen = list(st.session_state.get(assets_key, list(current)))
                if instrument_id not in chosen:
                    if len(chosen) >= 12:
                        st.warning("Tối đa 12 tài sản trong danh mục.")
                        return
                    st.session_state[assets_key] = [*chosen, instrument_id]

            asset_search(
                api,
                "Tìm mã hoặc tên tài sản trên Alpaca",
                f"asset-search-{context}",
                add_asset,
                fragment=creating,
            )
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
            name = st.text_input("Tên danh mục", value="") if creating else detail["name"]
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
            if creating:
                save = False
                create = st.form_submit_button(
                    "Tạo danh mục mới", type="primary", disabled=not cash_start and not selected
                )
            else:
                create = False
                save = st.form_submit_button(
                    "Lưu phiên bản mới",
                    disabled=not selected
                    or not version["allocations"]
                    or bool(version["transactions"]),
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
                created = api.request(
                    "POST", "portfolios", dict(payload, name=name, start_in_cash=cash_start)
                )
                st.session_state["new-portfolio-id"] = created["id"]
            else:
                api.request(
                    "PUT",
                    f"portfolios/{detail['id']}/configuration",
                    dict(payload, expected_version=detail["current_version"]),
                )
            clear_analysis()
            st.session_state["notice"] = (
                "Đã lưu danh mục từ tài sản xác minh trên Alpaca. Dashboard tự cập nhật."
            )
            st.rerun()
        if creating and st.button("Hủy tạo danh mục"):
            st.rerun(scope="app")
        if detail and not creating and st.button("Xem lịch sử phiên bản", key="versions"):
            versions = api.request("GET", f"portfolios/{detail['id']}/versions")
            st.dataframe(pd.DataFrame(versions), hide_index=True, width="stretch")


@st.dialog("Tạo danh mục mới", width="large")
def create_portfolio_dialog(api):
    try:
        portfolio_editor(api, creating=True)
    except APIError as error:
        st.error(str(error))


def main():
    if "api" not in st.session_state:
        st.session_state.api = APIClient(os.getenv("DOFIIN_API_URL", "http://127.0.0.1:8000"))
    api = st.session_state.api
    if new_id := st.session_state.pop("new-portfolio-id", None):
        st.session_state["management-profile"] = new_id
        st.session_state["management-search"] = ""
    profiles = load_portfolios(api)
    profiles.sort(key=lambda p: (p.get("profile_role") == "benchmark", p["name"]))
    by_id = {p["id"]: p for p in profiles}
    # Keep analysis filters independently of widgets, which Streamlit cleans up on hidden pages.
    filter_keys = [
        "analysis-start",
        "analysis-end",
        "analysis-rf",
        "analysis-short",
        "analysis-long",
        "benchmark-profile",
        "comparison-profiles",
        "focused-profile",
    ]
    saved_filters = st.session_state.setdefault("saved-analysis-filters", {})
    for key in filter_keys:
        if key in st.session_state:
            saved_filters[key] = st.session_state[key]
        elif key in saved_filters:
            st.session_state[key] = saved_filters[key]
    with st.sidebar:
        compact = st.session_state.get("sidebar-compact", False)

        def toggle_sidebar():
            st.session_state["sidebar-compact"] = not st.session_state.get("sidebar-compact", False)

        with st.container(key="sidebar-toggle"):
            st.button(
                "Mở rộng thanh bên" if compact else "Thu gọn thanh bên",
                icon=":material/keyboard_double_arrow_right:"
                if compact
                else ":material/keyboard_double_arrow_left:",
                help="Mở rộng thanh bên" if compact else "Thu gọn thanh bên",
                key="toggle-sidebar",
                on_click=toggle_sidebar,
                width="stretch",
            )
        sidebar_brand(compact=compact)
        pages = [
            ("Quản lý danh mục", ":material/account_balance_wallet:"),
            ("Hiệu suất", ":material/monitoring:"),
            ("Rủi ro", ":material/shield:"),
            ("Tín hiệu", ":material/ssid_chart:"),
            ("Kiểm thử", ":material/science:"),
            ("Yếu tố", ":material/donut_small:"),
        ]
        page = st.session_state.setdefault(
            "dashboard-page", "Quản lý danh mục" if len(profiles) < 2 else "Hiệu suất"
        )

        def navigate(target):
            st.session_state["dashboard-page"] = target

        with st.container(key="sidebar-navigation"):
            for index, (label, icon) in enumerate(pages):
                st.button(
                    label,
                    icon=icon,
                    key=f"nav-{index}",
                    width="stretch",
                    type="primary" if page == label else "secondary",
                    help=label,
                    on_click=navigate,
                    args=(label,),
                )
        st.divider()
    st.title(page)
    st.caption(
        "Tạo và quản trị các danh mục đầu tư của bạn."
        if page == "Quản lý danh mục"
        else "Theo dõi, so sánh và phân tích các danh mục đầu tư."
    )
    if notice := st.session_state.pop("notice", None):
        st.success(notice)
    if page == "Quản lý danh mục":
        with st.sidebar, st.container(key="management-filters"):
            query = st.text_input("Tìm danh mục", key="management-search")
            matching = [p for p in profiles if query.casefold() in p["name"].casefold()]
            managed = (
                st.selectbox(
                    "Danh mục cần quản lý",
                    [p["id"] for p in matching],
                    format_func=lambda p: by_id[p]["name"],
                    key="management-profile",
                )
                if matching
                else None
            )
        if st.button("＋ Tạo danh mục", type="primary"):
            create_portfolio_dialog(api)
        if managed:
            detail = api.request("GET", f"portfolios/{managed}")
            st.subheader(detail["name"])
            st.caption(f"Phiên bản {detail['current_version']} · USD")
        else:
            detail = None
            st.info(
                "Không tìm thấy danh mục. Đổi từ khóa hoặc bấm ＋ Tạo danh mục để bắt đầu."
                if profiles
                else "Chưa có danh mục. Bấm ＋ Tạo danh mục để bắt đầu."
            )
            return
        portfolio_editor(api, detail)
        if detail:
            transaction_editor(api, detail, clear_analysis)
            with st.expander("Thông tin danh mục"):
                with st.form(f"metadata-{detail['id']}-{detail['current_version']}"):
                    name = st.text_input("Tên hiển thị", value=detail["name"])
                    description = st.text_area("Mô tả", value=detail.get("description") or "")
                    metadata_saved = st.form_submit_button("Lưu thông tin")
                if metadata_saved:
                    api.request(
                        "PATCH",
                        f"portfolios/{detail['id']}",
                        {
                            "expected_version": detail["current_version"],
                            "name": name,
                            "description": description,
                        },
                    )
                    clear_analysis()
                    st.session_state["notice"] = "Đã cập nhật thông tin danh mục."
                    st.rerun()
        return
    if len(profiles) < 2:
        st.info("Tạo ít nhất hai danh mục tại Quản lý danh mục để chọn benchmark và so sánh.")
        return
    with st.sidebar, st.container(key="analysis-date-filters"):
        st.header("Bộ lọc phân tích")
        st.caption("Alpaca IEX · USD · Tự cập nhật mỗi 5 giây")
        start = st.date_input(
            "Từ ngày",
            key="analysis-start",
            value=date.today() - timedelta(days=365),
            min_value=date(2018, 1, 1),
            max_value=date.today(),
        )
        end = st.date_input(
            "Đến ngày",
            key="analysis-end",
            value=date.today(),
            min_value=date(2018, 1, 1),
            max_value=date.today(),
        )
        with st.expander("Tham số tính toán"):
            rf = st.number_input(
                "Lãi suất phi rủi ro (%/năm)",
                min_value=0.0,
                max_value=20.0,
                value=2.0,
                key="analysis-rf",
            )
            short = st.number_input(
                "MA ngắn (phiên)", min_value=2, max_value=100, value=20, key="analysis-short"
            )
            long = st.number_input(
                "MA dài (phiên)", min_value=3, max_value=250, value=50, key="analysis-long"
            )
        st.caption(
            "Giá và chỉ số cập nhật theo giao dịch IEX. Phiên chưa đóng là số liệu tạm tính. "
            "Lịch sử được đồng bộ tự động mỗi 5 phút; backtest là kiểm thử theo giả định."
        )
    benchmark_options = list(by_id)
    benchmark_default = next(
        (i for i, p in enumerate(profiles) if p.get("profile_role") == "benchmark"), 0
    )
    with st.sidebar, st.container(key="analysis-portfolio-filters"):
        benchmark = st.selectbox(
            "Mốc so sánh (benchmark)",
            benchmark_options,
            index=benchmark_default,
            format_func=lambda p: by_id[p]["name"],
            key="benchmark-profile",
        )
        options = [p for p in by_id if p != benchmark]
        selection_key = "comparison-profiles"
        if selection_key not in st.session_state:
            st.session_state[selection_key] = options[:2]
        else:
            valid_selection = [p for p in st.session_state[selection_key] if p in options]
            if valid_selection != st.session_state[selection_key]:
                st.session_state[selection_key] = valid_selection
        selected = st.multiselect(
            "Danh mục so sánh",
            options,
            format_func=lambda p: by_id[p]["name"],
            key=selection_key,
            help="Mặc định chọn 2 danh mục nếu có đủ. Thêm/bớt tùy ý; benchmark được chọn riêng.",
        )
        focus = st.selectbox(
            "Danh mục xem chi tiết",
            selected or list(by_id),
            format_func=lambda p: by_id[p]["name"],
            key="focused-profile",
        )
    if not selected:
        st.info(
            "Chọn một hoặc nhiều danh mục ở trên để so sánh. Bạn có thể tạo danh mục trong phần quản lý."
        )
        return
    render_dashboard(api, selected, benchmark, focus, start, end, rf / 100, short, long, page)


@st.fragment(run_every="5s")
def render_dashboard(api, selected, benchmark, focus, start, end, rf, short, long, page):
    try:
        with st.container():
            render_analysis(api, selected, benchmark, focus, start, end, rf, short, long, page)
    except APIError as error:
        st.error(str(error))


def render_analysis(api, selected, benchmark, focus, start, end, rf, short, long, page):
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
    color_controls(details, focus, benchmark)
    chart_data = ChartData(api, {p: {**o, "result": results[p]} for p, o in outputs.items()})
    if page == "Hiệu suất":
        views.comparison(results, details, benchmark_detail["name"], chart_data)
        views.portfolio(result, detail, chart_data, focus)
        with st.expander("Phương pháp và tải chuỗi phân tích"):
            st.write(metadata["methodology"])
            views.table(result["series"], "analysis-series")
    elif page == "Rủi ro":
        views.compare_risk(results, details, chart_data)
        views.risk(result, chart_data, focus)
    elif page == "Tín hiệu":
        views.table(
            [
                {"Danh mục": details[p]["name"], "Trạng thái": r["signals"]["current"]}
                for p, r in results.items()
            ],
            "signals-comparison",
        )
        views.signals(result)
    elif page == "Kiểm thử":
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
    elif page == "Yếu tố":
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
