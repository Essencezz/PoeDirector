from contextlib import closing
import streamlit as st
from sources import fetch
from storage import connect
from ggg_flips import catalog_items


@st.cache_data(ttl=3600, show_spinner=False)
def market_catalog():
    with closing(connect()) as db:
        try:
            payload, _ = fetch(db, "https://data.exiledata.dev/poe2/latest/normalized/base_items.min.json",
                               "", 24 * 3600)
            return catalog_items(payload)
        except (ValueError, KeyError, TypeError):
            return {}, {}
