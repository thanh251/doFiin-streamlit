"""Independent, remembered chart controls with shared provider requests."""

import streamlit as st

from app.chart_sampling import HISTORY_INTERVALS, MINUTE_INTERVALS, SECOND_INTERVALS, sample_rows
from dashboard.client import APIError

INTERVAL_LABELS = {
    **{v: v for v in SECOND_INTERVALS},
    **{v: v.replace("min", "p") for v in MINUTE_INTERVALS},
    "1d": "1 ngày",
    "1mo": "1 tháng",
    "1q": "1 quý",
}
MODES = {
    "Phút": SECOND_INTERVALS,
    "Giờ": MINUTE_INTERVALS,
    "Ngày": ("1d",),
    "Tháng": ("1mo",),
    "Quý": ("1q",),
}
WINDOWS = {
    "Phút": {60: "1 phút gần nhất", 300: "5 phút gần nhất", 900: "15 phút gần nhất"},
    "Giờ": {3600: "1 giờ gần nhất", 14400: "4 giờ gần nhất", 86400: "Phiên gần nhất"},
}


def remembered_widget(key, default):
    saved = st.session_state.setdefault("chart-preferences", {})
    if key not in st.session_state:
        st.session_state[key] = saved.get(key, default)


def remember(key):
    st.session_state.setdefault("chart-preferences", {})[key] = st.session_state[key]


def time_controls(key, label, *, history_only=False, default_mode="Ngày"):
    """Separate non-widget storage survives Streamlit page/widget cleanup."""
    mode_key = f"chart-mode:{key}"
    remembered_widget(mode_key, default_mode)
    with st.container(key=f"chart-controls-{key}"):
        mode = st.segmented_control(
            label,
            list(MODES)[2:] if history_only else list(MODES),
            key=mode_key,
            on_change=remember,
            args=(mode_key,),
            selection_mode="single",
            required=True,
        )
        if mode in WINDOWS:
            left, right = st.columns([3, 2], vertical_alignment="bottom")
            interval_key = f"chart-interval:{key}:{mode}"
            remembered_widget(interval_key, MODES[mode][0])
            with left:
                interval = st.segmented_control(
                    "Độ chi tiết",
                    list(MODES[mode]),
                    format_func=INTERVAL_LABELS.get,
                    key=interval_key,
                    on_change=remember,
                    args=(interval_key,),
                    selection_mode="single",
                    required=True,
                )
            window_key = f"chart-window:{key}:{mode}"
            remembered_widget(window_key, max(WINDOWS[mode]))
            with right:
                window = st.selectbox(
                    "Khoảng xem",
                    list(WINDOWS[mode]),
                    format_func=WINDOWS[mode].get,
                    key=window_key,
                    on_change=remember,
                    args=(window_key,),
                )
            st.caption(
                f"Mỗi điểm {INTERVAL_LABELS[interval]} · Tự cập nhật mỗi 5 giây · "
                "Chỉ áp dụng cho biểu đồ này."
            )
        else:
            interval, window = MODES[mode][0], None
            st.caption(
                f"Mỗi điểm {INTERVAL_LABELS[interval]} · Kỳ phân tích đã chọn · "
                "Mốc cuối kỳ là quan sát thực cuối cùng; kỳ hiện tại có thể chưa kết thúc."
            )
    previous_key = f"chart-previous:{key}"
    signature = (interval, window)
    previous = st.session_state.get(previous_key)
    st.session_state[previous_key] = signature
    if previous is not None and previous != signature:
        st.rerun(scope="app")
    return interval, window


class ChartData:
    def __init__(self, api, outputs):
        self.api, self.outputs = api, outputs
        self.loaded, self.errors = {}, {}

    def get(self, interval, portfolio_ids=None, window_seconds=None):
        wanted = tuple(portfolio_ids or self.outputs)
        cache_key = (interval, window_seconds)
        cache = self.loaded.setdefault(cache_key, {})
        missing = tuple(p for p in wanted if p not in cache)
        error_key = (cache_key, missing)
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
                        "window_seconds": window_seconds,
                    },
                )
                by_run = {item["id"]: item for item in response["results"]}
                cache.update({p: by_run[self.outputs[p]["id"]] for p in missing})
                if interval in HISTORY_INTERVALS:
                    # Preserve today's marked point; stored daily prices remain historical.
                    for p in missing:
                        cache[p]["series"] = sample_rows(
                            self.outputs[p]["result"]["series"], interval
                        )
            except APIError as error:
                self.errors[error_key] = error
                raise
        return {p: cache[p] for p in wanted}


def chart_control(data, key, label, portfolio_ids=None):
    interval, window = time_controls(key, label)
    if interval == "1d" and key != "asset-price":
        return None
    try:
        result = data.get(interval, portfolio_ids, window)
    except APIError as error:
        st.warning(f"Chưa có dữ liệu {INTERVAL_LABELS[interval]} cho biểu đồ này: {error}")
        return {}
    if any(item["stale"] for item in result.values()):
        st.warning("Dữ liệu phiên đã cũ; xem thời điểm trên trục biểu đồ.")
    for warning in dict.fromkeys(w for item in result.values() for w in item["warnings"]):
        if warning.startswith("Biểu đồ chuẩn hóa") and key == "asset-price":
            continue
        st.caption(warning)
    if key in {"drawdown", "comparison-risk"}:
        st.caption(
            "Drawdown lấy tại từng mốc từ đỉnh của chuỗi gốc; các thẻ chỉ số giữ kỳ phân tích ngày."
        )
    return result
