import time
from contextlib import closing
import streamlit as st
from sources import ninja_leagues
from storage import connect


@st.fragment(run_every=900)
def refresh_league_catalog():
    now = time.time()
    previous_check = st.session_state.get("league_catalog_checked_at")
    if previous_check is not None and now - previous_check < 900:
        return
    st.session_state["league_catalog_checked_at"] = now

    with closing(connect()) as db:
        try:
            catalog = ninja_leagues(db, "")
        except (ValueError, KeyError, TypeError):
            return
        previous = [tuple(row) for row in db.execute("SELECT id, name FROM leagues ORDER BY rowid")]
        if not catalog or previous == catalog:
            return
        with db:
            db.execute("DELETE FROM leagues")
            db.executemany("INSERT INTO leagues VALUES (?, ?)", catalog)
    st.rerun()


def choose_market_league(db):
    catalog = [row["name"] for row in db.execute("SELECT name FROM leagues ORDER BY rowid")]
    saved = [row["league"] for row in db.execute(
        "SELECT league FROM stats WHERE source='GGG' GROUP BY league ORDER BY MAX(seen) DESC, league"
    )]
    latest = catalog[0] if catalog else "Standard"
    leagues = list(dict.fromkeys([*catalog, *saved, "Standard", "Hardcore"]))
    selected = st.selectbox(
        "Лига", [None, *leagues], key="market_league_choice",
        format_func=lambda league: f"{latest} · авто" if league is None else league,
    )
    return latest if selected is None else selected
