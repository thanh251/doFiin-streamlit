"""Workspace-session chart colors keyed by portfolio ID, never by display name."""

import streamlit as st

from dashboard.theme import PALETTE


def color_for(portfolio_id):
    colors = st.session_state.setdefault("portfolio-chart-colors", {})
    if portfolio_id not in colors:
        colors[portfolio_id] = PALETTE[len(colors) % len(PALETTE)]
    return colors[portfolio_id]


def save_color(portfolio_id, key):
    st.session_state["portfolio-chart-colors"][portfolio_id] = st.session_state[key]


def color_controls(details, focus, benchmark):
    st.session_state["active-chart-portfolio"] = focus
    st.session_state["active-chart-benchmark"] = benchmark
    for portfolio_id in details:
        color_for(portfolio_id)
    with st.expander("Màu danh mục", icon=":material/palette:"):
        st.caption("Màu áp dụng cho mọi biểu đồ của danh mục trong phiên sử dụng này.")
        columns = st.columns(min(4, len(details)))
        for i, (portfolio_id, detail) in enumerate(details.items()):
            key = f"portfolio-color:{portfolio_id}"
            if key not in st.session_state:
                st.session_state[key] = color_for(portfolio_id)
            columns[i % len(columns)].color_picker(
                detail["name"] + (" · Benchmark" if portfolio_id == benchmark else ""),
                key=key,
                on_change=save_color,
                args=(portfolio_id, key),
            )
