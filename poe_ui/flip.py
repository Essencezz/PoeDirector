import time
from contextlib import closing
from html import escape
import streamlit as st
from sources import stamp
from storage import connect
from ggg_flips import (
    DIVINE_ORB,
    PRICE_HISTORY_HOURS,
    currency_icon,
    currency_name,
    historical_rates,
    latest_markets,
    route_price_history,
)
from currency_picker import pick_currency
from theoretical import ranked_routes
from .routes import show_exchange_card
from .market_data import market_catalog
from .charts import show_expanded_price_chart, show_hourly_chart
from .refresh import history_revision, poll_history


@st.cache_data(max_entries=32, show_spinner=False)
def best_ggg_routes(edges, base, capital):
    return ranked_routes(edges, base, capital, max_steps=5, limit=1, by_margin=False)


def ggg_flips(league, contact, auto):
    boundary = int(time.time()) // 3600 * 3600

    @st.fragment
    def refresh():
        now = int(time.time())
        with closing(connect()) as db:
            hours = [boundary - offset * 3600 for offset in range(1, 4)]

            if error := st.session_state.get("ggg_flip_error"):
                st.warning(f"Ошибка обновления GGG: {error}")
            route_key = f"follow-route:{league}"
            cursor_key = f"follow-step:{league}"
            active = st.session_state.get(route_key)
            markets = latest_markets(db, league, hours[-1], boundary) if not active else []
            if not active and not markets:
                st.info("Нет сохранённых часовых данных для этой лиги.")
                return
            names, icons = market_catalog()
            if active:
                base, capital, final, spent, steps = active
            else:
                currencies = sorted({row[key] for row in markets for key in ("item", "unit")},
                                    key=lambda item: (currency_name(item, names).casefold(), item))
                default = next((i for i, item in enumerate(currencies)
                                if item.rsplit("/", 1)[-1] == "CurrencyAddModToRare"), 0)
                budget_column, currency_column = st.columns(2)
                with budget_column:
                    capital = st.number_input("Стартовый капитал", min_value=1, value=100, step=1,
                                              help="Максимальная сумма, которую можно вложить в маршрут.")
                with currency_column:
                    base = pick_currency("Валюта расчёта", [(item,) for item in currencies], default,
                                         key=f"base:{league}", names=names, icons=icons)[0]
                edges = tuple(historical_rates(markets))
                routes = best_ggg_routes(edges, base, capital)
                with st.expander("Как рассчитан маршрут"):
                    st.caption("GGG · последние 3 завершённых часа. Перед обменом сверьте заявки в игре.")
                    st.caption(f"Пар в срезах лиги: {len(markets):,}. Поиск по всем парам, до 5 обменов "
                               "с возвратом в валюту расчёта. Сортировка по прибыли, затем по марже. "
                               "Размер шага ограничен объёмом совершённых за час сделок.")
                if not routes:
                    st.info("По этим часовым курсам и бюджету прибыльных маршрутов не найдено.")
                    return

                final, spent, steps = routes[0]
            label = currency_name(base, names)
            profit = final - capital
            oldest = min(edge.seen for edge, _, _ in steps)
            legs = [edge for edge, _, _ in steps]
            histories = route_price_history(db, league, legs, boundary)

            def step_chart(index):
                item = legs[index].get
                unit = "Сферы возвышения" if item == DIVINE_ORB else "Божественные сферы"
                item_label = currency_name(item, names)
                points = histories[index]
                with st.container(key=f"route-mini-chart-{index}"):
                    show_hourly_chart(item_label, unit, points, boundary, hours=5, height=280)
                    if points:
                        with st.container(key=f"route-chart-controls-{index}"):
                            if st.button("24 ч", key=f"route-expand-chart-{index}",
                                         help="Открыть график за 24 часа"):
                                show_expanded_price_chart(item_label, unit, points, boundary)

            metrics = [("Вкладываешь", f"{spent:,}"), ("Расчётный итог", f"{spent + profit:,}"),
                       ("Прибыль", f"{profit:+,}")]
            metrics = [(title, value.replace(",", " ")) for title, value in metrics]
            icon = currency_icon(base, icons)
            art = (f'<img src="{escape(icon, quote=True)}" alt="" width="32" height="32">' if icon else "")
            summary = "".join(f'<div><span class="route-summary-label">{title}</span>'
                              f'<strong><span>{value}</span>{art}</strong>'
                              f'<span>{escape(label)}</span></div>' for title, value in metrics)
            st.markdown(f'<div class="route-summary">{summary}</div>', unsafe_allow_html=True)
            st.caption(f"Самая старая котировка: {(now - oldest) // 60} мин · {stamp(oldest)}"
                       + (f" · Остаток вне обмена: {capital - spent:,} {label}".replace(",", " ") if capital > spent else ""))
            current = st.session_state.get(cursor_key, 0) if active else None
            if active:
                if current == len(steps):
                    st.success("Маршрут завершён")
                else:
                    st.markdown(f"**Текущий шаг {current + 1} из {len(steps)}**")
                if st.button("К расчёту маршрутов", key="release-route"):
                    del st.session_state[route_key]
                    st.session_state.pop(cursor_key, None)
                    st.rerun(scope="fragment")
            elif st.button("Следовать маршруту", key="follow-route", type="primary"):
                st.session_state[route_key] = (base, capital, final, spent, steps)
                st.session_state[cursor_key] = 0
                st.rerun(scope="fragment")

            for index, step in enumerate(steps):
                with st.container(key=f"route-step-frame-{index}"):
                    show_exchange_card(index, step, names, icons, current)
                    edge = step[0]
                    chart_key = f"chart:{league}:{index}:{edge.give}:{edge.get}"
                    opened = st.session_state.get(chart_key, False)
                    with st.container(key=f"route-step-controls-{index}"):
                        st.button("Скрыть график" if opened else "Развернуть график",
                                  icon=":material/close:" if opened else ":material/show_chart:",
                                  key=f"toggle-{chart_key}", on_click=st.session_state.__setitem__,
                                  args=(chart_key, not opened))
                if current == index:
                    st.button("Обмен выполнен", key=f"complete-step-{index}", type="primary",
                              on_click=st.session_state.__setitem__, args=(cursor_key, index + 1))
                if opened:
                    step_chart(index)

    refresh()
    if auto:
        with closing(connect()) as db:
            revision = history_revision(db, league, boundary, PRICE_HISTORY_HOURS)
        poll_history(league, contact, boundary, PRICE_HISTORY_HOURS, revision)
