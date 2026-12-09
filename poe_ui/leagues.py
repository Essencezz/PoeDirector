import sqlite3
import time
from contextlib import closing
import streamlit as st
from sources import ninja_leagues
from storage import connect, preference, save_preference
from .refresh import market_executor


def update_league_catalog():
    with closing(connect()) as db:
        try:
            catalog = ninja_leagues(db, "")
        except (ValueError, KeyError, TypeError):
            return False
        previous = [tuple(row) for row in db.execute("SELECT id, name FROM leagues ORDER BY rowid")]
        if not catalog or previous == catalog:
            return False
        with db:
            db.execute("DELETE FROM leagues")
            db.executemany("INSERT INTO leagues VALUES (?, ?)", catalog)
    return True


@st.fragment(run_every=15)
def refresh_league_catalog():
    future = st.session_state.get("league_catalog_future")
    if future is not None:
        if not future.done():
            return
        st.session_state.pop("league_catalog_future")
        try:
            changed = future.result()
        except sqlite3.OperationalError:
            st.session_state.pop("league_catalog_checked_at", None)
            return
        if changed:
            st.rerun()
    now = time.monotonic()
    if now < st.session_state.get("league_catalog_checked_at", float("-inf")) + 900:
        return
    st.session_state["league_catalog_checked_at"] = now
    st.session_state["league_catalog_future"] = market_executor().submit(update_league_catalog)


def choose_market_league(db):
    catalog = [row["name"] for row in db.execute("SELECT name FROM leagues ORDER BY rowid")]
    saved = [row["league"] for row in db.execute(
        "SELECT league FROM stats WHERE source='GGG' GROUP BY league ORDER BY MAX(seen) DESC, league"
    )]
    latest = catalog[0] if catalog else "Standard"
    leagues = list(dict.fromkeys([*catalog, *saved, "Standard", "Hardcore"]))
    remember = preference(db, "remember_league", "1") == "1"
    restoring = "market_league_choice" not in st.session_state
    pending = st.session_state.get("unverified_league")
    if pending and pending != st.session_state.get("market_league_choice"):
        st.session_state.pop("unverified_league", None)
        pending = None
    if remember and (restoring or pending):
        restored = preference(db, "last_league") if restoring else pending
        if restored and catalog and restored not in {*catalog, "Standard", "Hardcore"}:
            st.info(f"Лига «{restored}» больше не в каталоге. Выбрана «{latest}».")
            restored = latest
        if catalog:
            st.session_state.pop("unverified_league", None)
        elif restored:
            st.session_state["unverified_league"] = restored
        if restored:
            leagues = list(dict.fromkeys([*leagues, restored]))
            st.session_state["market_league_choice"] = restored
    selected = st.selectbox(
        "Лига", [None, *leagues], key="market_league_choice",
        format_func=lambda league: f"{latest} · авто" if league is None else league,
    )
    if remember:
        save_preference(db, "last_league", selected or "")
    return latest if selected is None else selected
