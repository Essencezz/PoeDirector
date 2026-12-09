from html import escape
import json
import time
from contextlib import closing
from hashlib import sha256
import streamlit as st
from storage import connect, preference, save_preference
from ggg_flips import (
    DIVINE_ORB,
    EXALTED_ORB,
    currency_name,
    popular_price_history,
)
from .routes import currency_chip
from .market_data import market_catalog
from .charts import show_hourly_chart
from .refresh import history_revision, poll_history

FAVORITES_PREFERENCE_KEY = "market_favorites"
SORT_OPTIONS = ("По объёму", "Рост %", "Падение %", "Избранные сверху")


def _load_favorites(db):
    raw = preference(db, FAVORITES_PREFERENCE_KEY, "[]")
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return [item for item in data if isinstance(item, str)] if isinstance(data, list) else []


def _toggle_favorite(item):
    with closing(connect()) as db:
        favorites = _load_favorites(db)
        if item in favorites:
            favorites = [fav for fav in favorites if fav != item]
        else:
            favorites.append(item)
        save_preference(db, FAVORITES_PREFERENCE_KEY, json.dumps(favorites))


def _reset_market_filters():
    st.session_state["market_history_search"] = ""
    if "market_history_only_favorites" in st.session_state:
        st.session_state["market_history_only_favorites"] = False


def _price_change(points):
    if len(points) >= 2:
        return float(points[-1][1] / points[0][1] - 1)
    return None


def _format_price(item, points):
    if not points:
        return "Нет данных"
    unit_label = "Возв." if item == DIVINE_ORB else "Бож."
    return f"{format(float(points[-1][1]), '.4g').replace('.', ',')} {unit_label}"


def _filter_and_sort_history(history, names, favorite_set, query, sort_mode, only_favorites):
    entries = []
    normalized_query = query.strip().lower()
    for item, points in history:
        if only_favorites and item not in favorite_set:
            continue
        label = currency_name(item, names)
        if normalized_query and normalized_query not in label.lower():
            continue
        entries.append((item, points, label, _price_change(points)))

    if sort_mode == "Рост %":
        entries.sort(key=lambda entry: (entry[3] is None, -(entry[3] or 0.0)))
    elif sort_mode == "Падение %":
        entries.sort(key=lambda entry: (entry[3] is None, entry[3] or 0.0))
    elif sort_mode == "Избранные сверху":
        entries.sort(key=lambda entry: entry[0] not in favorite_set)
    return entries


def ggg_history(league, contact, auto):
    periods = {"7д": 168, "3д": 72, "1д": 24, "6ч": 6, "1ч": 1}
    now = int(time.time())
    boundary = now // 3600 * 3600

    @st.fragment
    def render():
        period = st.segmented_control("Период изменения цены", list(periods),
                                      default="1д", key="market_history_period")
        history_hours = periods[period or "1д"] + 1
        with closing(connect()) as db:
            key = (league, boundary, history_hours, history_revision(db, league, boundary, history_hours))
            cached = st.session_state.get("market_history_cache")
            if cached is None or cached[0] != key:
                history = popular_price_history(db, league, boundary, limit=None, hours=history_hours)
                st.session_state["market_history_cache"] = (key, history)
            else:
                history = cached[1]
            favorites = _load_favorites(db)
            favorite_set = set(favorites)
            st.caption("Показываем, как изменилась цена за выбранный период по данным GGG.")
            if st.session_state.get("ggg_flip_error"):
                st.warning("Не удалось обновить цены. Пока показываем последние сохранённые данные.")
            if not history:
                st.info("Пока нет сохранённых данных для этой лиги за выбранный период.")
                return
            names, icons = market_catalog()
            changes = [
                (currency_name(item, names), change)
                for item, points in history
                if (change := _price_change(points)) is not None
            ]
            top_gainer = max(changes, key=lambda pair: pair[1], default=None)
            top_loser = min(changes, key=lambda pair: pair[1], default=None)
            gainer_text = f"{top_gainer[0]} ({top_gainer[1]:+.2%})" if top_gainer else "Нет данных"
            loser_text = f"{top_loser[0]} ({top_loser[1]:+.2%})" if top_loser else "Нет данных"
            st.html(
                '<div class="market-kpi-bar">'
                f'<div class="market-kpi-card"><small>Валют с ценами</small><strong>{len(history)}</strong></div>'
                f'<div class="market-kpi-card"><small>Избранных</small><strong>{len(favorites)}</strong></div>'
                f'<div class="market-kpi-card"><small>Лидер роста</small><strong class="market-change-up">{escape(gainer_text)}</strong></div>'
                f'<div class="market-kpi-card"><small>Лидер падения</small><strong class="market-change-down">{escape(loser_text)}</strong></div>'
                '</div>'
            )

            search_col, sort_col, fav_col = st.columns([2, 2, 1], vertical_alignment="bottom")
            with search_col:
                query = st.text_input(
                    "Поиск валюты",
                    placeholder="Название валюты…",
                    key="market_history_search",
                )
            with sort_col:
                sort_mode = st.selectbox(
                    "Сортировка",
                    SORT_OPTIONS,
                    key="market_history_sort",
                )
            with fav_col:
                if favorites:
                    only_favorites = st.toggle("Только избранные", key="market_history_only_favorites")
                else:
                    st.session_state.pop("market_history_only_favorites", None)
                    only_favorites = False

            filtered = _filter_and_sort_history(
                history, names, favorite_set, query, sort_mode, only_favorites,
            )
            if not filtered:
                conditions = []
                if query.strip():
                    conditions.append(f"поиск «{query.strip()}»")
                if only_favorites:
                    conditions.append("только избранные")
                st.info("Ничего не найдено" + (f" ({', '.join(conditions)})" if conditions else "") + ".")
                st.button(
                    "Сбросить фильтры",
                    key="market_history_reset_filters",
                    on_click=_reset_market_filters,
                )
                return

            visible_key = f"market-visible:{league}:{period}"
            visible_count = st.session_state.get(visible_key, 50)
            for item, points, label, change in filtered[:visible_count]:
                row_key = sha256(f"{league}:{item}".encode()).hexdigest()[:16]
                if change is not None:
                    direction = "up" if change > 0 else "down" if change < 0 else "flat"
                    summary = f"{change:+.2%}" if change else "0.00%"
                else:
                    direction, summary = "flat", "Мало данных"
                price_text = _format_price(item, points)
                is_fav = item in favorite_set
                with st.container(key=f"market-history-row-{row_key}", border=True):
                    star_col, details, control = st.columns([1, 8, 1], vertical_alignment="center")
                    with star_col:
                        st.button(
                            "",
                            key=f"market-fav-{row_key}",
                            type="tertiary",
                            icon=":material/star:" if is_fav else ":material/star_border:",
                            help=f"{'Убрать из избранного' if is_fav else 'В избранное'}: {label}",
                            on_click=_toggle_favorite,
                            args=(item,),
                        )
                    with details:
                        st.html(
                            f'<div class="market-currency-row">'
                            f'<span class="market-currency-name">{currency_chip(label, item, icons)}</span>'
                            f'<span class="market-currency-price">{escape(price_text)}</span>'
                            f'<span class="market-change-{direction}">{summary}</span></div>',
                        )
                    with control:
                        chart_key = f"market-chart-open-{row_key}"
                        opened = st.session_state.get(chart_key, False)
                        st.button(
                            "", key=f"market-chart-arrow-{row_key}", type="tertiary",
                            icon=":material/expand_less:" if opened else ":material/expand_more:",
                            help=f"{'Свернуть' if opened else 'Раскрыть'} график: {label}",
                            on_click=st.session_state.__setitem__, args=(chart_key, not opened),
                        )
                    if opened:
                        quote = EXALTED_ORB if item == DIVINE_ORB else DIVINE_ORB
                        show_hourly_chart(label, currency_name(quote, names), points, boundary,
                                          hours=history_hours, height=230, show_change=False)

            if visible_count < len(filtered):
                st.button(
                    f"Показать ещё {min(50, len(filtered) - visible_count)} · {visible_count} из {len(filtered)}",
                    key="market-history-show-more",
                    on_click=st.session_state.__setitem__, args=(visible_key, visible_count + 50),
                )

    render()
    if auto:
        _, _, active_hours, revision = st.session_state["market_history_cache"][0]
        poll_history(league, contact, boundary, active_hours, revision)
