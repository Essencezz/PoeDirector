from collections.abc import Callable
from dataclasses import dataclass
from sqlite3 import Connection

import streamlit as st
from sources import stamp
from storage import preference, save_preference
from .refresh import check_latest, latest_snapshot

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
    show_craft_calculator(db, league)


def render_settings(db, league, auto):
    with st.container(key="settings-launch", border=True):
        st.subheader("При запуске")
        labels = {key: screen.title for key, screen in SCREENS.items() if key != "settings"}
        labels["last"] = "Последняя открытая"
        options = list(labels)
        startup = preference(db, "startup", "flip")
        choice = st.selectbox("Стартовая вкладка", options, format_func=labels.get,
                              index=options.index(startup) if startup in options else 0,
                              key="settings_startup")
        save_preference(db, "startup", choice)
        remember = st.toggle("Запоминать последнюю лигу",
                               value=preference(db, "remember_league", "1") == "1", key="settings_remember")
        save_preference(db, "remember_league", str(int(remember)))
        save_preference(db, "last_league", (st.session_state.get("market_league_choice") or "") if remember else "")

    with st.container(key="settings-market", border=True):
        st.subheader("Рыночные данные")
        enabled = st.toggle("Автообновление GGG", value=preference(db, "auto_update", "1") == "1",
                              key="settings_auto")
        save_preference(db, "auto_update", str(int(enabled)))
        st.caption("Загружает часовые срезы во вкладках «Флип валюты» и «Обзор рынка».")
        st.divider()

        status, action = st.columns([2, 1], vertical_alignment="center")
        with status:
            st.markdown("**Состояние данных**")
            st.caption(f"Лига · {league}")
        with action:
            requested = st.button("Проверить сейчас", icon=":material/refresh:", width="stretch")
        if requested:
            try:
                updated = check_latest(db, league)
            except (ValueError, KeyError, TypeError) as exc:
                st.warning(f"Не удалось проверить данные GGG: {exc}")
            else:
                st.success("Загружен новый срез" if updated else "Новых данных пока нет")

        hour = latest_snapshot(db, league)
        checked = db.execute("SELECT checked FROM ggg_checks WHERE league=?", (league,)).fetchone()
        snapshot, last_check = st.columns(2)
        with snapshot:
            st.caption("Последний срез")
            st.markdown(stamp(hour) if hour is not None else "Нет данных")
        with last_check:
            st.caption("Последняя проверка")
            st.markdown(stamp(checked[0]) if checked else "Ещё не выполнялась")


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
    startup = preference(db, "startup", "flip")
    if startup == "last":
        startup = preference(db, "last_tab", "flip")
    active = st.query_params.get("tab", startup)
    if active not in SCREENS:
        active = "flip"
    if st.query_params.get("tab") != active:
        st.query_params["tab"] = active
    save_preference(db, "last_tab", active)
    screen = SCREENS[active]
    with st.container(key="section-heading"):
        st.markdown(f'<header class="scanner-heading" data-section="{active}"><h1>{screen.title}</h1></header>',
                    unsafe_allow_html=True)
    with st.sidebar.container(key="league-panel"):
        league = choose_market_league(db)
    with st.sidebar.container(key="section-navigation"):
        for key in SCREENS:
            if key != "settings":
                navigation_button(key, active, "market-nav")
    auto = screen.uses_market_updates and preference(db, "auto_update", "1") == "1"
    with st.sidebar.container(key="navigation-footer"):
        navigation_button("settings", active, "market-nav")
    with st.container(key="compact-navigation"):
        for key in SCREENS:
            if key != "settings":
                navigation_button(key, active, "compact-nav", compact=True)
        navigation_button("settings", active, "compact-nav", compact=True)
    with st.container(key=f"section-content-{active}"):
        screen.render(db, league, auto)
    refresh_league_catalog()
