import time
from contextlib import closing
from hashlib import sha256
import streamlit as st
from storage import connect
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


def ggg_history(league, contact, auto):
    periods = {"7д": 168, "3д": 72, "1д": 24, "6ч": 6, "1ч": 1}
    period = st.segmented_control("Период изменения цены", list(periods),
                                  default="1д", key="market_history_period")
    history_hours = periods[period or "1д"] + 1
    now = int(time.time())
    boundary = now // 3600 * 3600

    @st.fragment
    def render():
        with closing(connect()) as db:
            key = (league, boundary, history_hours, history_revision(db, league, boundary, history_hours))
            cached = st.session_state.get("market_history_cache")
            if cached is None or cached[0] != key:
                history = popular_price_history(db, league, boundary, limit=None, hours=history_hours)
                st.session_state["market_history_cache"] = (key, history)
            else:
                history = cached[1]
            st.caption("Часовые данные GGG · изменение между первой и последней доступной ценой за период.")
            if error := st.session_state.get("ggg_flip_error"):
                st.warning(f"Ошибка обновления GGG: {error}")
            if not history:
                st.info("Пока нет сохранённых данных для этой лиги за выбранный период.")
                return
            names, icons = market_catalog()
            visible_key = f"market-visible:{league}:{period}"
            visible_count = st.session_state.get(visible_key, 50)
            for item, points in history[:visible_count]:
                row_key = sha256(f"{league}:{item}".encode()).hexdigest()[:16]
                label = currency_name(item, names)
                if len(points) >= 2:
                    change = float(points[-1][1] / points[0][1] - 1)
                    direction = "up" if change > 0 else "down" if change < 0 else "flat"
                    summary = f"{change:+.2%}" if change else "0.00%"
                else:
                    direction, summary = "flat", "Мало данных"
                with st.container(key=f"market-history-row-{row_key}", border=True):
                    details, control = st.columns([5, 1], vertical_alignment="center")
                    with details:
                        st.html(
                            f'<div class="market-currency-row"><span class="market-currency-name">'
                            f'{currency_chip(label, item, icons)}</span>'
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

            if visible_count < len(history):
                st.button(
                    f"Показать ещё {min(50, len(history) - visible_count)} · {visible_count} из {len(history)}",
                    key="market-history-show-more",
                    on_click=st.session_state.__setitem__, args=(visible_key, visible_count + 50),
                )

    render()
    if auto:
        revision = st.session_state["market_history_cache"][0][-1]
        poll_history(league, contact, boundary, history_hours, revision)
