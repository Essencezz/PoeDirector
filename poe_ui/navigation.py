from collections.abc import Callable
from dataclasses import dataclass
from sqlite3 import Connection

import streamlit as st

from .craft import show_craft_calculator
from .flip import ggg_flips
from .leagues import choose_market_league, refresh_league_catalog
from .market import ggg_history
from .trade_form import build_trade_search


@dataclass(frozen=True)
class Screen:
    title: str
    icon: str
    render: Callable[[Connection, str, bool], None]
    uses_market_updates: bool = False


def render_flip(db, league, auto):
    ggg_flips(league, "", auto)


def render_market(db, league, auto):
    build_trade_search(db, league)
    ggg_history(league, "", auto)


def render_craft(db, league, auto):
    show_craft_calculator(db)


def market_update_option():
    def remember():
        st.session_state["auto_update_ggg"] = st.session_state["_auto_update_ggg"]

    return st.checkbox("Автообновление GGG", value=st.session_state.get("auto_update_ggg", True),
                       key="_auto_update_ggg", on_change=remember,
                       help="Автоматически загружать часовые срезы GGG.")


def render_settings(db, league, auto):
    market_update_option()


SCREENS = {
    "flip": Screen("Флип валюты", ":material/swap_horiz:", render_flip, True),
    "market": Screen("Обзор рынка", ":material/monitoring:", render_market, True),
    "settings": Screen("Настройки", ":material/settings:", render_settings),
    "craft": Screen("Калькулятор крафта", ":material/construction:", render_craft),
}


def navigation_button(key, active, prefix, compact=False):
    screen = SCREENS[key]
    st.button(screen.title, icon=screen.icon, help=screen.title,
              key=f"{prefix}-{key}", type="primary" if key == active else "secondary",
              width="content" if compact else "stretch",
              on_click=st.query_params.__setitem__, args=("tab", key))


def render_application(db):
    active = st.query_params.get("tab", "flip")
    if active not in SCREENS:
        active = "flip"
    if st.query_params.get("tab") != active:
        st.query_params["tab"] = active
    screen = SCREENS[active]
    st.markdown(f'<header class="scanner-heading"><span>PoeDirector</span><h1>{screen.title}</h1></header>',
                unsafe_allow_html=True)
    with st.sidebar.container(key="league-panel"):
        league = choose_market_league(db)
    with st.sidebar.container(key="section-navigation"):
        for key in SCREENS:
            if key != "settings":
                navigation_button(key, active, "market-nav")
    auto = False
    if screen.uses_market_updates:
        with st.sidebar.container(key="market-options"):
            auto = market_update_option()
    with st.sidebar.container(key="navigation-footer"):
        navigation_button("settings", active, "market-nav")
    with st.container(key="compact-navigation"):
        for key in SCREENS:
            if key != "settings":
                navigation_button(key, active, "compact-nav", compact=True)
        navigation_button("settings", active, "compact-nav", compact=True)
    with st.spinner(f"Загружаем раздел «{screen.title}»…"):
        screen.render(db, league, auto)
    refresh_league_catalog()
