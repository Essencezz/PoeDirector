import time
from contextlib import closing
from hashlib import sha256
import streamlit as st
from storage import connect
from ggg_flips import (
    DIVINE_ORB,
    EXALTED_ORB,
    PRICE_HISTORY_HOURS,
    currency_name,
    popular_price_history,
)
from .routes import currency_chip
from .market_data import market_catalog
from .charts import show_hourly_chart
from .refresh import refresh_ggg_hours


def ggg_history(league, contact, auto):
    @st.fragment(run_every=15 if auto else None)
    def refresh():
        with closing(connect()) as db:
            now = int(time.time())
            boundary = now // 3600 * 3600
            if auto:
                hours = [boundary - offset * 3600 for offset in range(1, 4)]
                refresh_ggg_hours(db, league, contact, now, boundary, hours)
            history = popular_price_history(db, league, boundary)
            st.caption("GGG · последние 24 завершённых часа UTC. Рейтинг по обороту, пересчитанному в Божественные сферы.")
            if error := st.session_state.get("ggg_flip_error"):
                st.warning(f"Ошибка обновления GGG: {error}")
            if not history:
                st.info("Пока нет сохранённых данных для графиков этой лиги.")
                return
            names, icons = market_catalog()
            for index in range(0, len(history), 2):
                columns = st.columns(2)
                for column, (item, points) in zip(columns, history[index:index + 2]):
                    with column:
                        with st.container(key=f"market-history-card-{sha256(item.encode()).hexdigest()[:16]}",
                                          border=True):
                            label = currency_name(item, names)
                            quote = EXALTED_ORB if item == DIVINE_ORB else DIVINE_ORB
                            show_hourly_chart(label, currency_name(quote, names), points, boundary,
                                              hours=PRICE_HISTORY_HOURS, height=230, show_change=False,
                                              heading=currency_chip(label, item, icons))

    refresh()
