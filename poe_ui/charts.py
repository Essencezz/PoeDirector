from datetime import datetime, timezone
import altair as alt
import streamlit as st
from sources import stamp, use_utc
from ggg_flips import PRICE_HISTORY_HOURS


def show_hourly_chart(label, unit, points, boundary, hours, height, *, show_change=True, heading=None, polished=False):
    cutoff = boundary - hours * 3600
    points = [point for point in points if cutoff <= point[0] < boundary]
    if not points:
        st.caption(f"{label} · пока нет почасовых данных GGG")
        return

    baseline = points[0][1]
    values, segment, previous = [], 0, None
    for hour, price, _ in points:
        if previous is not None and hour - previous != 3600:
            segment += 1
        values.append({"hour_offset": (hour - cutoff) // 3600,
                       "hour_label": stamp(hour), "price": float(price),
                       "change": float(price / baseline - 1), "segment": segment})
        previous = hour
    low = min(value["price"] for value in values)
    high = max(value["price"] for value in values)
    padding = (high - low) * 0.15 if high > low else high * 0.01
    domain = [max(0, low - padding), high + padding]
    title = f"{label} {values[-1]['change']:+.3%}" if show_change else label
    latest_price = points[-1][1]
    if latest_price > baseline:
        color = "#7acba3"
    elif latest_price < baseline:
        color = "#ee8d95"
    else:
        color = "#a5afc1"
    if heading is not None:
        change = f"{values[-1]['change']:+.3%}" if len(points) > 1 else "—"
        st.markdown(
            f'<h3 class="market-history-title" style="color:{color}">{heading}'
            f'<span class="market-history-change">{change}</span></h3>',
            unsafe_allow_html=True,
        )
    price_text = format(float(latest_price), ".6g").replace(".", ",")
    st.caption(f"Цена за 1 · {label} — {price_text} ({unit}) · {stamp(points[-1][0])}")
    utc = use_utc()
    date_format = "%d.%m" if hours <= 5 else "%d.%m.%Y"
    to_dt = (lambda ts: datetime.fromtimestamp(ts, timezone.utc)) if utc else (lambda ts: datetime.fromtimestamp(ts).astimezone())
    first_date = to_dt(points[0][0]).strftime(date_format)
    last_date = to_dt(points[-1][0]).strftime(date_format)
    dates = first_date if first_date == last_date else f"{first_date} — {last_date}"
    tz_label = "UTC" if utc else (datetime.now().astimezone().tzname() or "Локальное время")
    time_fn = "utcFormat" if utc else "timeFormat"
    tick_step = 1 if hours <= 7 else 3 if hours <= 25 else 24
    tick_format = "%d.%m" if hours > 25 else "%H:%M"
    chart = alt.Chart(alt.Data(values=values)).mark_line(
        color=color, point=alt.OverlayMarkDef(color=color, filled=True),
    ).encode(
        x=alt.X("hour_offset:Q", title=f"{dates} · {tz_label}",
                axis=alt.Axis(values=list(range(0, hours, tick_step)),
                              titleAnchor="start",
                              labelExpr=f"{time_fn}({cutoff * 1000} + datum.value * 3600000, '{tick_format}')"),
                scale=alt.Scale(domain=[0, hours], nice=False)),
        order=alt.Order("hour_offset:Q"),
        detail=alt.Detail("segment:N"),
        y=alt.Y("price:Q", title=unit,
                axis=alt.Axis(format=".6~g", tickCount=4),
                scale=alt.Scale(domain=domain, nice=False, zero=False)),
        tooltip=[
            alt.Tooltip("hour_label:N", title="Дата UTC" if utc else "Дата"),
            alt.Tooltip("change:Q", title="От первой цены", format="+.3~%"),
            alt.Tooltip("price:Q", title=unit, format=".10~g"),
        ],
    ).properties(height=height)
    if polished:
        shade = alt.Gradient(
            gradient="linear", x1=0, x2=0, y1=0, y2=1,
            stops=[alt.GradientStop(offset=0, color=color),
                   alt.GradientStop(offset=1, color="transparent")],
        )
        area = chart.mark_area(color=shade, opacity=0.24, clip=True).encode(
            y2=alt.Y2(datum=domain[0]),
        )
        line = chart.mark_line(
            color=color, strokeWidth=2.5, clip=True,
            point=alt.OverlayMarkDef(color=color, filled=True, size=34),
        )
        chart = (alt.layer(area, line)
                 .properties(height=height, padding={"left": 10, "top": 10, "right": 10, "bottom": 10}, background="#1c2028")
                 .configure_view(stroke=None)
                 .configure_axis(gridColor="#363d48", gridOpacity=0.6, domain=False,
                                 labelColor="#d1d7e1", titleColor="#a8b3c5", tickColor="#485363",
                                 labelPadding=5, titlePadding=8))
    if show_change and not polished:
        chart = chart.properties(title=alt.TitleParams(text=title, color=color))
    st.altair_chart(chart, width="stretch")


@st.dialog("История цены за 24 часа", width="large")
def show_expanded_price_chart(label, unit, points, boundary):
    show_hourly_chart(label, unit, points, boundary, hours=PRICE_HISTORY_HOURS, height=380)
