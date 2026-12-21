"""Alpaca-backed suggestions shared by portfolio creation and transaction entry."""

from base64 import b64encode
from functools import lru_cache
from urllib.parse import urlencode

import streamlit as st
from streamlit_searchbox import st_searchbox

from dashboard.client import APIError
from dashboard.theme import ASSETS


@lru_cache(maxsize=1)
def dropdown_style():
    # Component iframes do not inherit the app's @font-face rules.
    fonts = []
    for weight in (400, 500):
        for subset, unicode_range in (
            ("latin", "U+0000-00FF,U+2000-206F,U+20AC"),
            (
                "vietnamese",
                "U+0102-0103,U+0110-0111,U+0128-0129,U+0168-0169,U+01A0-01A1,U+01AF-01B0,U+0300-0301,U+0303-0304,U+0308-0309,U+0323,U+0329,U+1EA0-1EF9,U+20AB",
            ),
        ):
            data = b64encode(
                (ASSETS / "fonts" / f"geist-{subset}-{weight}-normal.woff2").read_bytes()
            ).decode()
            fonts.append(
                {
                    "fontFamily": "GeistSearch",
                    "fontStyle": "normal",
                    "fontWeight": weight,
                    "fontDisplay": "swap",
                    "src": f"url(data:font/woff2;base64,{data}) format('woff2')",
                    "unicodeRange": unicode_range,
                }
            )
    family = "GeistSearch, -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif"
    return {
        "wrapper": {"fontFamily": family, "fontSize": "14px", "padding": "2px"},
        "clear": {
            "icon": "cross",
            "width": 16,
            "height": 16,
            "stroke": "#7b8798",
            "clearable": "always",
        },
        "dropdown": {"width": 17, "height": 17, "rotate": True, "stroke": "#64748b"},
        "searchbox": {
            "control": {
                "@font-face": fonts,
                "fontFamily": family,
                "fontSize": "14px",
                "minHeight": "46px",
                "padding": "3px 7px",
                "backgroundColor": "#ffffff",
                "border": "1px solid #d7dee7",
                "borderRadius": "8px",
                "color": "#142337",
                "&:hover": {"borderColor": "#94a3b8"},
                "&:focus-within": {
                    "borderColor": "#687fa6",
                    "boxShadow": "0 0 0 3px rgba(104,127,166,.14)",
                },
            },
            "input": {
                "fontFamily": family,
                "fontSize": "14px",
                "fontWeight": 400,
                "color": "#142337",
            },
            "placeholder": {"fontFamily": family, "fontSize": "14px", "color": "#8894a5"},
            "singleValue": {"fontFamily": family, "fontSize": "14px", "color": "#142337"},
            "menuList": {
                "fontFamily": family,
                "padding": "6px",
                "borderRadius": "8px",
                "border": "1px solid #e2e8f0",
                "boxShadow": "0 8px 24px rgba(20,35,55,.08)",
                "maxHeight": "280px",
                "backgroundColor": "#ffffff",
            },
            "option": {
                "fontFamily": family,
                "fontSize": "14px",
                "fontWeight": 500,
                "lineHeight": "1.5",
                "padding": "11px 12px",
                "margin": "2px 0",
                "borderRadius": "5px",
                "color": "#24354b",
                "cursor": "pointer",
                "overflowWrap": "anywhere",
                "&:hover": {"backgroundColor": "#fef3c7", "color": "#142337"},
                "&:active": {"backgroundColor": "#fae9a5"},
            },
        },
    }


def suggestions(api, term, catalog):
    query = term.strip()[:100]
    if not query:
        return [], None
    page = api.request("GET", "instruments/alpaca?" + urlencode({"query": query, "limit": 20}))
    catalog.update({row["id"]: row for row in page["items"]})
    return [(f"{row['symbol']} · {row['name']}", row["id"]) for row in page["items"]], page


def asset_search(api, label, key, on_select, *, fragment=False):
    catalog = st.session_state.setdefault("asset_catalog", {})
    status_key = key + ":status"

    def search(term):
        try:
            options, page = suggestions(api, term, catalog)
            st.session_state[status_key] = dict(
                query=term.strip(),
                count=len(options),
                error=None,
                more=bool(page and page.get("next_offset") is not None),
            )
            return options
        except APIError as error:
            st.session_state[status_key] = dict(
                query=term.strip(), count=0, error=str(error), more=False
            )
            return []

    def select(instrument_id):
        on_select(instrument_id)
        # This is an add/select action, so the same symbol can be selected again after removal.
        st.session_state[key]["result"] = None

    st_searchbox(
        search,
        label=label,
        placeholder="Nhập mã hoặc tên công ty…",
        key=key,
        debounce=350,
        clear_on_submit=True,
        submit_function=select,
        rerun_scope="fragment" if fragment else "app",
        default_options=[
            (f"{row['symbol']} · {row['name']}", row["id"]) for row in list(catalog.values())[:20]
        ],
        style_overrides=dropdown_style(),
    )
    status = st.session_state.get(status_key)
    if status and status["error"]:
        st.warning("Không tải được gợi ý Alpaca: " + status["error"])
    elif status and status["query"] and not status["count"]:
        st.info("Không tìm thấy mã phù hợp trên Alpaca IEX. Thử mã hoặc tên khác.")
    elif status and status["more"]:
        st.caption("Có nhiều kết quả hơn; nhập thêm để thu hẹp tìm kiếm.")
