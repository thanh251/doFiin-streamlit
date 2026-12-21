"""Presentation layer for Streamlit; no market data or account state is changed."""

from base64 import b64encode
from functools import lru_cache
from pathlib import Path

import streamlit as st

ASSETS = Path(__file__).parent / "assets"
PALETTE = ["#142337", "#687fa6", "#c19845", "#3c7771", "#a65d40", "#8a77a8", "#577e96", "#899650"]


@lru_cache(maxsize=1)
def font_faces():
    faces = []
    ranges = {
        "latin": "U+0000-00FF,U+0131,U+0152-0153,U+02BB-02BC,U+02C6,U+02DA,U+02DC,U+2000-206F,U+20AC,U+2122,U+2191,U+2193,U+2212,U+2215,U+FEFF,U+FFFD",
        "vietnamese": "U+0102-0103,U+0110-0111,U+0128-0129,U+0168-0169,U+01A0-01A1,U+01AF-01B0,U+0300-0301,U+0303-0304,U+0308-0309,U+0323,U+0329,U+1EA0-1EF9,U+20AB",
    }
    for family, weights in [("geist", [400, 500, 600]), ("space-grotesk", [600])]:
        for weight in weights:
            for subset, unicode_range in ranges.items():
                data = b64encode(
                    (ASSETS / "fonts" / f"{family}-{subset}-{weight}-normal.woff2").read_bytes()
                ).decode()
                faces.append(
                    f"@font-face{{font-family:'{family}';font-style:normal;font-weight:{weight};font-display:swap;src:url(data:font/woff2;base64,{data}) format('woff2');unicode-range:{unicode_range};}}"
                )
    return "".join(faces)


def apply_theme():
    st.html("<style>" + font_faces() + (ASSETS / "dashboard.css").read_text() + "</style>")


def masthead():
    st.html(
        """<div class="df-masthead"><div class="df-brand"><span class="df-mark" aria-hidden="true"><i></i><i></i><i></i></span>doFiin<span class="df-divider"></span><span class="df-workspace">Không gian đầu tư</span></div><span class="df-source">Alpaca · IEX <span>/ USD</span></span></div>"""
    )


def sidebar_brand(*, compact=False):
    st.html(
        f"""<div class="df-sidebar-brand{" df-sidebar-compact" if compact else ""}"><span class="df-mark" aria-hidden="true"><i></i><i></i><i></i></span>doFiin</div><div class="df-sidebar-label">KHÔNG GIAN ĐẦU TƯ</div>"""
    )
