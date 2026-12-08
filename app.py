import base64
from contextlib import closing
from pathlib import Path

import streamlit as st

from poe_ui.navigation import render_application
from storage import connect


st.set_page_config(page_title="PoeDirector", layout="wide")
style = Path(__file__).with_name("style.css").read_text(encoding="utf-8-sig")
background = Path(__file__).with_name("mountain-village.webp")
if background.is_file():
    encoded = base64.b64encode(background.read_bytes()).decode("ascii")
    style += f'\n:root {{ --scanner-background: url("data:image/webp;base64,{encoded}"); }}'
st.markdown(f"<style>{style}</style>", unsafe_allow_html=True)
with closing(connect()) as database:
    render_application(database)
