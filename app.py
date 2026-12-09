import base64
from contextlib import closing
from pathlib import Path

import streamlit as st

from poe_ui.navigation import render_application
from storage import connect


st.set_page_config(page_title="PoeDirector", layout="wide")


@st.cache_resource
def _load_theme_css(style_mtime, background_mtime):
    style = Path(__file__).with_name("style.css").read_text(encoding="utf-8-sig")
    background = Path(__file__).with_name("mountain-village.webp")
    if background.is_file():
        encoded = base64.b64encode(background.read_bytes()).decode("ascii")
        style += f'\n:root {{ --scanner-background: url("data:image/webp;base64,{encoded}"); }}'
    return f"<style>{style}</style>"


_style_path = Path(__file__).with_name("style.css")
_bg_path = Path(__file__).with_name("mountain-village.webp")
st.html(_load_theme_css(
    _style_path.stat().st_mtime,
    _bg_path.stat().st_mtime if _bg_path.is_file() else 0,
))
with closing(connect()) as database:
    render_application(database)
