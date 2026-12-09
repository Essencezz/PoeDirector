import logging
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from html import escape
from sqlite3 import Connection, OperationalError
import time

import streamlit as st
from sources import set_use_utc, stamp
from storage import connect, preference, save_preference
from .refresh import check_latest, history_revision, latest_snapshot, poll_history, snapshot_update_label

from .craft import show_craft_calculator
from .flip import ggg_flips
from .leagues import choose_market_league, refresh_league_catalog
from .market import ggg_history
from .trade_form import build_trade_search


logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Screen:
    title: str
    icon: str
    render: Callable[[Connection, str, bool], None]
    uses_market_updates: bool = False


def render_flip(db, league, auto):
    ggg_flips(league, "", auto)


def render_market(db, league, auto):
    tab_history, tab_trade = st.tabs(["История валют", "Поиск на Trade"])
    with tab_history:
        ggg_history(league, "", auto)
    with tab_trade:
        build_trade_search(db, league)


def render_craft(db, league, auto):
    show_craft_calculator(db, league)


def render_settings(db, league, auto):
    @st.fragment
    def settings_fragment():
        with closing(connect()) as frag_db:
            with st.container(key="settings-launch", border=True):
                st.subheader("При запуске")
                labels = {key: screen.title for key, screen in SCREENS.items() if key != "settings"}
                labels["last"] = "Последняя открытая"
                options = list(labels)
                startup = preference(frag_db, "startup", "flip")
                choice = st.selectbox("Стартовая вкладка", options, format_func=labels.get,
                                      index=options.index(startup) if startup in options else 0,
                                      key="settings_startup")
                save_preference(frag_db, "startup", choice)
                remember = st.toggle("Запоминать последнюю лигу",
                                     value=preference(frag_db, "remember_league", "1") == "1", key="settings_remember")
                save_preference(frag_db, "remember_league", str(int(remember)))
                save_preference(frag_db, "last_league",
                                (st.session_state.get("market_league_choice") or "") if remember else "")

            with st.container(key="settings-market", border=True):
                st.subheader("Рыночные данные")
                auto_enabled = preference(frag_db, "auto_update", "1") == "1"
                enabled = st.toggle("Автообновление GGG", value=auto_enabled,
                                    key="settings_auto")
                save_preference(frag_db, "auto_update", str(int(enabled)))
                if enabled != auto_enabled:
                    st.rerun()
                st.caption("Пока PoeDirector открыт, он каждый час проверяет, появились ли новые цены.")
                utc_enabled = st.toggle("Показывать время в UTC", value=preference(frag_db, "use_utc", "0") == "1",
                                        key="settings_use_utc")
                save_preference(frag_db, "use_utc", str(int(utc_enabled)))
                set_use_utc(utc_enabled)
                st.divider()

                status, action = st.columns([2, 1], vertical_alignment="center")
                with status:
                    st.markdown("**Состояние данных**")
                    st.caption(f"Лига · {league}")
                with action:
                    requested = st.button("Проверить сейчас", icon=":material/refresh:", width="stretch")
                if requested:
                    try:
                        feedback = check_latest(frag_db, league)
                    except (ValueError, KeyError, TypeError, OperationalError):
                        logger.exception("GGG price check failed")
                        st.warning("Не удалось проверить цены. Попробуйте позже.")
                    else:
                        st.info(feedback)

                hour = latest_snapshot(frag_db, league)
                checked = frag_db.execute("SELECT checked FROM ggg_checks WHERE league=?", (league,)).fetchone()
                snapshot, last_check = st.columns(2)
                with snapshot:
                    st.caption("Цены за час, начавшийся в")
                    st.markdown(stamp(hour) if hour is not None else "Нет данных")
                with last_check:
                    st.caption("Последняя проверка")
                    st.markdown(stamp(checked[0]) if checked else "Ещё не выполнялась")

    settings_fragment()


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
    set_use_utc(preference(db, "use_utc", "0") == "1")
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
    with st.sidebar.container(key="market-freshness"):
        st.html(f'<div class="market-freshness-status">{escape(snapshot_update_label(db, latest_snapshot(db, league)))}</div>')
        if st.button("Обновить", icon=":material/refresh:", key="sidebar_refresh_ggg", width="stretch"):
            try:
                feedback = check_latest(db, league)
            except (ValueError, KeyError, TypeError, OperationalError):
                logger.exception("GGG price refresh failed")
                st.warning("Не удалось обновить цены. Пока показываем последние сохранённые данные.")
            else:
                st.session_state["sidebar_refresh_feedback"] = feedback
                st.rerun()
        if feedback := st.session_state.pop("sidebar_refresh_feedback", None):
            st.html(f'<div class="market-freshness-feedback">{escape(feedback)}</div>')
    with st.sidebar.container(key="section-navigation"):
        for key in SCREENS:
            if key != "settings":
                navigation_button(key, active, "market-nav")
    auto = preference(db, "auto_update", "1") == "1"
    with st.sidebar.container(key="navigation-footer"):
        navigation_button("settings", active, "market-nav")
    with st.container(key="compact-navigation"):
        for key in SCREENS:
            if key != "settings":
                navigation_button(key, active, "compact-nav", compact=True)
        navigation_button("settings", active, "compact-nav", compact=True)
    with st.container(key=f"section-content-{active}"):
        screen.render(db, league, auto and screen.uses_market_updates)
    if auto and not screen.uses_market_updates:
        boundary = int(time.time()) // 3600 * 3600
        poll_history(league, "", boundary, 3, history_revision(db, league, boundary, 3))
    refresh_league_catalog()
