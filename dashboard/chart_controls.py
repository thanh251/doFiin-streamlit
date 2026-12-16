"""Independent controls at each chart, with shared per-render provider requests."""

import streamlit as st

from dashboard.client import APIError

INTERVAL_LABELS = {"1d": "1 ngày", "1min": "1 phút", "1s": "1 giây"}


class ChartData:
    def __init__(self, api, outputs):
        self.api, self.outputs = api, outputs
        self.loaded, self.errors = {}, {}

    def get(self, interval, portfolio_ids=None):
        wanted = tuple(portfolio_ids or self.outputs)
        cache = self.loaded.setdefault(interval, {})
        missing = tuple(p for p in wanted if p not in cache)
        error_key = (interval, missing)
        if error_key in self.errors:
            raise self.errors[error_key]
        if missing:
            try:
                response = self.api.request(
                    "POST",
                    "dashboard/chart-series",
                    {
                        "run_ids": [self.outputs[p]["id"] for p in missing],
                        "interval": interval,
                    },
                )
                by_run = {item["id"]: item for item in response["results"]}
                cache.update({p: by_run[self.outputs[p]["id"]] for p in missing})
            except APIError as error:
                self.errors[error_key] = error
                raise
        return {p: cache[p] for p in wanted}


def chart_control(data, key, label, intervals=("1d", "1min", "1s"), portfolio_ids=None):
    interval = st.selectbox(
        label, list(intervals), format_func=INTERVAL_LABELS.get, key=f"chart-interval:{key}"
    )
    # Rebuild the page when a chart changes mode. Timed fragments then keep the same
    # structure; this avoids racing a layout change against an in-flight auto refresh.
    previous_key = f"chart-previous:{key}"
    previous = st.session_state.get(previous_key)
    st.session_state[previous_key] = interval
    if previous is not None and previous != interval:
        st.rerun(scope="app")
    if interval == "1d":
        return None
    st.caption(
        (
            "Mỗi điểm 1 giây · 15 phút gần nhất"
            if interval == "1s"
            else "Mỗi điểm 1 phút · cửa sổ một ngày của phiên có dữ liệu gần nhất"
        )
        + ". Tự cập nhật mỗi 5 giây. Chỉ áp dụng cho biểu đồ này."
    )
    try:
        result = data.get(interval, portfolio_ids)
    except APIError as error:
        st.warning(f"Chưa có dữ liệu {INTERVAL_LABELS[interval]} cho biểu đồ này: {error}")
        return {}
    if any(item["stale"] for item in result.values()):
        st.warning("Dữ liệu phiên đã cũ; xem thời điểm trên trục biểu đồ.")
    for warning in dict.fromkeys(w for item in result.values() for w in item["warnings"]):
        if warning.startswith("Biểu đồ chuẩn hóa"):
            if key == "asset-price":
                continue
            if key in {"drawdown", "comparison-risk"}:
                st.caption(
                    "Drawdown tính từ đỉnh trong cửa sổ đang xem; các thẻ chỉ số giữ kỳ phân tích ngày."
                )
                continue
        st.caption(warning)
    return result
