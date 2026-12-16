"""Journal UI for executions already made by the user; never sends broker orders."""

from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import pandas as pd
import streamlit as st

from dashboard.client import APIError
from dashboard.views import fmt

VN = ZoneInfo("Asia/Ho_Chi_Minh")
NY = ZoneInfo("America/New_York")
COLUMNS = {
    "symbol": "Mã",
    "quantity": "Số lượng",
    "average_cost": "Giá vốn bình quân (USD)",
    "cost_basis": "Tổng giá vốn (USD)",
    "price": "Giá Alpaca (USD)",
    "market_value": "Giá trị thị trường (USD)",
    "realized_pnl": "Lãi/lỗ đã chốt (USD)",
    "unrealized_pnl": "Lãi/lỗ chưa chốt (USD)",
    "weight": "Tỷ trọng",
}


@st.fragment(run_every="5s")
def live_book(api, portfolio_id):
    try:
        book = api.request("GET", f"portfolios/{portfolio_id}/ledger")
        for col, key, label in zip(
            st.columns(4),
            ["portfolio_value", "cash", "realized_pnl", "unrealized_pnl"],
            ["Giá trị danh mục (USD)", "Tiền mặt (USD)", "Lãi/lỗ đã chốt", "Lãi/lỗ chưa chốt"],
            strict=True,
        ):
            col.metric(label, fmt(book[key]))
        st.caption(f"Định giá Alpaca: {book['as_of']} · Phiên bản {book['version']}")
        if book["stale"]:
            st.warning(
                "Một số vị thế chưa có giá mới; xem thời điểm dữ liệu. Giá trị thiếu để trống."
            )
        for warning in book["warnings"]:
            st.warning(warning)
        if book["positions"]:
            st.dataframe(
                pd.DataFrame(book["positions"]).rename(columns=COLUMNS),
                hide_index=True,
                width="stretch",
                key=f"ledger-book-{portfolio_id}",
            )
        else:
            st.info("Chưa có vị thế; toàn bộ vốn đang là tiền mặt.")
        return book
    except APIError as error:
        st.warning(f"Chưa tải được sổ danh mục: {error}")
        return None


@st.fragment(run_every="5s")
def execution_reference(api, instrument_id, portfolio_id):
    try:
        item = api.request("POST", "dashboard/asset-quotes", {"instrument_ids": [instrument_id]})[
            "items"
        ][0]
        st.caption(
            f"Tham khảo Alpaca: {item['symbol']} · {fmt(item['price'])} USD · {item['as_of'] or 'chưa có giá'}. "
            "Giá khớp bên dưới cần nhập theo giao dịch của bạn."
        )
    except APIError as error:
        st.caption(f"Chưa có giá tham khảo: {error}")


def transaction_editor(api, detail, on_saved):
    with st.expander("Sổ giao dịch · Mua, bán và vị thế hiện tại"):
        st.caption(
            "Ghi nhận giao dịch đã khớp của bạn. Thao tác ở đây không gửi lệnh mua/bán đến sàn."
        )
        if st.button("Tải lại sổ", key=f"reload-ledger-{detail['id']}"):
            st.rerun()
        book = live_book(api, detail["id"])
        version = detail["latest_version"]
        catalog = st.session_state.setdefault("asset_catalog", {})
        if book:
            catalog.update({i["id"]: i for i in book["instruments"]})
        query = st.text_input(
            "Tìm tài sản để mua/bán trên Alpaca", key=f"ledger-search-{detail['id']}"
        )
        if query.strip():
            try:
                page = api.request(
                    "GET", "instruments/alpaca?" + urlencode({"query": query.strip(), "limit": 20})
                )
                catalog.update({i["id"]: i for i in page["items"]})
                if not page["items"]:
                    st.info("Không tìm thấy tài sản phù hợp có dữ liệu Alpaca IEX.")
            except APIError as error:
                st.warning(str(error))
        if not catalog:
            st.info("Tìm mã trên Alpaca để ghi giao dịch đầu tiên.")
            return
        instrument_id = st.selectbox(
            "Tài sản giao dịch",
            list(catalog),
            format_func=lambda i: f"{catalog[i]['symbol']} · {catalog[i]['name']}",
            key=f"trade-asset-{detail['id']}",
        )
        execution_reference(api, instrument_id, detail["id"])
        today = datetime.now(VN)
        with st.form(f"trade-{detail['id']}-{detail['current_version']}"):
            side = st.radio(
                "Loại giao dịch",
                ["BUY", "SELL"],
                format_func={"BUY": "Mua", "SELL": "Bán"}.get,
                horizontal=True,
            )
            cols = st.columns(2)
            day = cols[0].date_input(
                "Ngày khớp lệnh (giờ Việt Nam)",
                value=today.date(),
                min_value=date.fromisoformat(version["purchase_date"])
                if version["purchase_date"]
                else date(2018, 1, 1),
                max_value=today.date(),
            )
            clock = cols[1].time_input(
                "Giờ khớp lệnh (Việt Nam)",
                value=today.replace(second=0, microsecond=0).time(),
                step=1,
            )
            quantity = st.text_input("Số lượng khớp", placeholder="Ví dụ: 10 hoặc 0.5")
            price = st.text_input(
                "Giá khớp thực tế (USD)",
                placeholder="Nhập giá khớp, không dùng giá hiện tại cho lệnh quá khứ",
            )
            fee = st.text_input("Phí giao dịch (USD)", value="0")
            preview = st.form_submit_button("Xem trước thay đổi")
            save = st.form_submit_button(
                "Ghi giao dịch", type="primary", disabled=not version["purchase_date"]
            )
        if preview or save:
            try:
                q, p, f = (Decimal(value.strip()) for value in (quantity, price, fee))
                if not all(v.is_finite() for v in (q, p, f)) or q <= 0 or p <= 0 or f < 0:
                    raise ValueError("Số lượng và giá phải dương, phí không được âm.")
                execution = datetime.combine(day, clock, VN).astimezone(UTC)
                trade = {
                    "instrument_id": instrument_id,
                    "side": side,
                    "date": execution.astimezone(NY).date().isoformat(),
                    "executed_at": execution.isoformat(),
                    "quantity": format(q, "f"),
                    "price": format(p, "f"),
                    "fee": format(f, "f"),
                }
                payload = {
                    "expected_version": detail["current_version"],
                    "transactions": [*version["transactions"], trade],
                }
                if preview:
                    proposal = api.request(
                        "POST", f"portfolios/{detail['id']}/transactions/preview", payload
                    )
                    st.success(f"Sau giao dịch: tiền mặt {fmt(proposal['cash'])} USD.")
                    st.dataframe(
                        pd.DataFrame(proposal["positions"]).rename(columns=COLUMNS),
                        hide_index=True,
                        width="stretch",
                    )
                else:
                    api.request("PUT", f"portfolios/{detail['id']}/transactions", payload)
                    on_saved()
                    st.session_state["notice"] = (
                        "Đã ghi giao dịch, cập nhật vị thế và tạo phiên bản mới."
                    )
                    st.rerun()
            except (InvalidOperation, ValueError, APIError) as error:
                st.error(str(error) or "Nhập số lượng, giá và phí hợp lệ.")
        st.caption(
            "Giá vốn bình quân bao gồm phí mua. Chưa tự hạch toán cổ tức/chia tách; không có nạp/rút vốn ngoài."
        )
        if version["transactions"]:
            names = {i: row["symbol"] for i, row in catalog.items()}
            rows = [
                {**trade, "symbol": names.get(trade["instrument_id"], trade["instrument_id"])}
                for trade in version["transactions"]
            ]
            frame = pd.DataFrame(rows).drop(columns="instrument_id")
            st.subheader("Lịch sử mua/bán")
            st.dataframe(
                frame.rename(
                    columns={
                        "date": "Ngày New York",
                        "executed_at": "Thời điểm khớp (UTC)",
                        "symbol": "Mã",
                        "side": "Mua/Bán",
                        "quantity": "Số lượng",
                        "price": "Giá khớp",
                        "fee": "Phí",
                    }
                ),
                hide_index=True,
                width="stretch",
            )
            st.download_button(
                "Xuất sổ giao dịch CSV",
                frame.to_csv(index=False).encode("utf-8-sig"),
                file_name=f"giao-dich-{detail['id']}.csv",
                key="export-transactions",
            )
