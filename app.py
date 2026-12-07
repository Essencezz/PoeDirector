import base64
import json
import re
import time
from contextlib import closing, nullcontext
from datetime import datetime, timezone
from pathlib import Path
from hashlib import sha256
from html import escape
from urllib.parse import urlencode

import altair as alt
import streamlit as st

from engine import Quote, hourly, scan
from sources import CATEGORIES, GGG, fetch, ggg_hour, ninja_leagues, ninja_overview, ninja_url, stamp
from storage import connect
from ggg_flips import (DIVINE_ORB, EXALTED_ORB, PRICE_HISTORY_HOURS, catalog_items, currency_icon, currency_name,
                       historical_rates, latest_markets, popular_price_history, route_price_history)
from currency_picker import pick_currency
from craft_simulator import (ATLAS_CLASSES, CraftState, MAGIC_ONLY, RARITY_LABELS, apply_outcome, available_actions,
                             grouped_mod_matches, load_pool_classes, load_pools, mod_id, mod_key, mod_label,
                             parse_item, pool_options, roll_pool)
from craft_value import build_targets, matching_references, reachable_targets, recommend_action, step_value
from craft_guides import (PATCH, GuideAccessDenied, add_guide_by_url, add_guide_from_text,
                          patch_for_league, refresh_guides, saved_guides, search_guides)
from trade_search import (ITEM_CATEGORIES, KNOWN_TRADE_BASES, catalog_stat_ids, parse_trade_stats,
                          rare_trade_url, resolve_trade_base, stat_key, stat_suggestions, trade_base_options, trade_stat_id)
from watchlist import market_watch
from theoretical import alternative_exit, flip_targets, latest_overviews, market_rates, ranked_routes
from snapshot import CSV_HEADER, parse_snapshot, save_snapshot


def observations(db, league, latest=False):
    query = "SELECT * FROM quotes WHERE league=? ORDER BY seen DESC, id DESC"
    rows = db.execute(query, (league,)).fetchall()
    if not latest:
        return rows
    directions = {}
    for row in rows:
        directions.setdefault((row["give"], row["get"]), row)
    return list(directions.values())


def quote_table(rows, now, ttl):
    return [
        {"Отдаю": row["give"], "Получаю": row["get"],
         "Отдаю за лот": row["pay"], "Получаю за лот": row["receive"],
         "Доступно лотов": row["lots"], "Золото за лот": row["gold"],
         "Источник": row["source"], "Наблюдение": stamp(row["seen"]),
         "Статус": ("Снята" if row["lots"] == 0 else
                    "В пределах срока" if 0 <= now - row["seen"] <= ttl else "Просрочена")}
        for row in rows
    ]


def quote_form(db, league):
    st.subheader("Добавить наблюдение")
    st.caption("Введите один наблюдаемый уровень цены. Для обратного обмена введите отдельную котировку. Ноль лотов снимает последнее наблюдение этого направления.")
    with st.form("new_quote", clear_on_submit=True):
        left, right = st.columns(2)
        give = left.text_input("Отдаю валюту или предмет").strip()
        get = right.text_input("Получаю валюту или предмет").strip()
        pay = left.number_input("Количество отдаваемого за лот", min_value=1, step=1)
        receive = right.number_input("Количество получаемого за лот", min_value=1, step=1)
        lots = left.number_input("Доступно целых лотов", min_value=0, value=1, step=1)
        gold = right.number_input("Золото за лот", min_value=0, step=1)
        age = st.number_input("Сколько минут назад наблюдали", min_value=0, max_value=10080, step=1)
        if st.form_submit_button("Сохранить котировку"):
            if not give or not get or give == get:
                st.error("Укажите две разные валюты или предмета.")
            else:
                with db:
                    db.execute(
                        "INSERT INTO quotes(league,give,get,pay,receive,lots,gold,seen) "
                        "VALUES (?,?,?,?,?,?,?,?)",
                        (league, give, get, pay, receive, lots, gold, int(time.time()) - age * 60),
                    )
                st.success("Котировка сохранена.")


def import_snapshot(db, league):
    with st.expander("Импорт котировок из CSV"):
        st.caption("Укажите последнюю наблюдаемую цену для каждого направления. Укажите целые лоты и время ISO 8601 с часовым поясом.")
        st.download_button("Скачать заголовки CSV", CSV_HEADER, "quotes.csv", "text/csv")
        source = st.text_input("Источник наблюдений")
        upload = st.file_uploader("Файл CSV с открытыми котировками", type=["csv"])
        if st.button("Импортировать", disabled=upload is None or not source.strip()):
            try:
                rows = parse_snapshot(upload.getvalue(), int(time.time()))
                save_snapshot(db, league, rows, source.strip())
            except ValueError as exc:
                st.error(str(exc))
            else:
                st.success(f"Проверено строк: {len(rows)}. Дубли пропущены.")


def currency_chip(label, item, icons=None, *, amount=None):
    icon = currency_icon(item, icons)
    if not icon and amount is None:
        return escape(label)
    art = f'<img src="{escape(icon, quote=True)}" alt="" width="32" height="32">' if icon else ""
    name = f"<span>{escape(label)}</span>"
    tooltip = ""
    if amount is not None:
        tooltip = f' title="{escape(label, quote=True)}"'
        name = (f'<span class="scanner-step-amount">{escape(amount)}</span>'
                f'<span class="scanner-step-currency-name">{escape(label)}</span>')
    return f'<span class="scanner-currency"{tooltip}>{art}{name}</span>'


def show_route_copy_list(items, icons=None):
    if not hasattr(st.components, "v2"):
        for label, item in items:
            name_area, copy_area = st.columns([1, 3])
            with name_area:
                st.markdown(currency_chip(label, item, icons), unsafe_allow_html=True)
            with copy_area:
                st.code(label, language=None, wrap_lines=True)
        return

    component = st.components.v2.component(
        "market_route_copy_list",
        html='<ol aria-label="Валюты для поиска"></ol><div class="status" role="status"></div>',
        css="""
            ol { list-style: none; margin: 0; padding: 0; }
            li {
                display: grid; grid-template-columns: 1.8rem minmax(0, 1fr) auto;
                align-items: center; gap: .75rem; padding: .3rem 0;
            }
            button {
                font: inherit; color: inherit; background: var(--st-secondary-background-color);
                border: 1px solid rgba(128, 128, 128, .45); border-radius: .4rem;
                display: grid; place-items: center; width: 2rem; height: 2rem;
                padding: 0; cursor: pointer;
            }
            .currency-icon { width: 1.8rem; height: 1.8rem; object-fit: contain; }
            .copy-icon { position: relative; width: 1rem; height: 1rem; }
            .copy-icon::before, .copy-icon::after {
                content: ''; position: absolute; width: .62rem; height: .7rem;
                border: 1px solid currentColor; border-radius: .12rem;
            }
            .copy-icon::before { top: 0; left: 0; }
            .copy-icon::after {
                bottom: 0; right: 0; background: var(--st-secondary-background-color);
            }
            button:hover, button:focus-visible { border-color: var(--st-primary-color); }
            .status { font-size: .85rem; }
            .status:not(:empty) { margin-top: .3rem; }
        """,
        js="""
            export default function ({parentElement, data}) {
                const list = parentElement.querySelector('ol');
                const status = parentElement.querySelector('.status');
                status.textContent = '';
                list.replaceChildren(...data.items.map(({label, icon}) => {
                    const row = document.createElement('li');
                    const art = document.createElement(icon ? 'img' : 'span');
                    if (icon) {
                        art.className = 'currency-icon';
                        art.alt = '';
                        art.src = icon;
                    }
                    const name = document.createElement('span');
                    name.textContent = label;
                    const button = document.createElement('button');
                    button.type = 'button';
                    const glyph = document.createElement('span');
                    glyph.className = 'copy-icon';
                    glyph.setAttribute('aria-hidden', 'true');
                    button.append(glyph);
                    button.setAttribute('aria-label', 'Скопировать: ' + label);
                    button.title = button.getAttribute('aria-label');
                    button.onclick = async () => {
                        try {
                            await navigator.clipboard.writeText(label);
                            status.textContent = 'Скопировано: ' + label;
                        } catch {
                            const field = document.createElement('textarea');
                            field.value = label;
                            row.append(field);
                            field.select();
                            let copied = false;
                            try {
                                copied = document.execCommand('copy');
                            } catch {}
                            if (copied) {
                                field.remove();
                                button.focus();
                                status.textContent = 'Скопировано: ' + label;
                            } else {
                                status.textContent = 'Нажмите Ctrl+C, чтобы скопировать выделенное название.';
                            }
                        }
                    };
                    row.append(art, name, button);
                    return row;
                }));
            }
        """,
    )
    component(
        data={"items": [{"label": label, "icon": currency_icon(item, icons)} for label, item in items]},
        key="route-currency-copy-list",
    )


def show_route(title, steps, note="", currencies=None, icons=None, show_step_chart=None, copy_items=None):
    heading_area = st.container(key="market-trade-heading") if copy_items else nullcontext()
    with heading_area:
        st.subheader(title)
    route_area = nullcontext()
    if copy_items:
        with st.container(key="market-trade-route"):
            copy_area, route_area = st.columns([3, 7], gap="medium")
        with copy_area:
            st.caption("Валюты по шагам маршрута")
            show_route_copy_list(copy_items, icons)
    with route_area:
        for index, (give, get) in enumerate(steps, start=1):
            left, right = escape(give), escape(get)
            if currencies:
                paid, _, give_name = give.partition(" ")
                received, _, get_name = get.partition(" ")
                left = currency_chip(give_name, currencies[index - 1][0], icons, amount=paid)
                right = currency_chip(get_name, currencies[index - 1][1], icons, amount=received)
            chart_open = False
            step_area, chart_area = st.columns([2, 1]) if show_step_chart else (None, None)
            frame = step_area.container(key=f"route-step-frame-{index}") if step_area is not None else nullcontext()
            with frame:
                st.markdown(
                    '<div class="scanner-step">'
                    f'<span class="scanner-step-number">{index}</span>'
                    f'<span class="scanner-step-exchange">{left} <span class="scanner-step-arrow">→</span> {right}</span>'
                    '</div>', unsafe_allow_html=True,
                )
                if show_step_chart:
                    pair = currencies[index - 1] if currencies else (give, get)
                    state_key = f"route-chart-open:{index}:{pair}"
                    chart_open = st.session_state.get(state_key, False)
                    with st.container(key=f"route-step-controls-{index}"):
                        st.button(
                            "Скрыть график" if chart_open else "Развернуть график",
                            key=f"route-toggle-chart-{index}",
                            icon=":material/close:" if chart_open else ":material/show_chart:",
                            help="Скрыть график цен" if chart_open else "Развернуть график цен",
                            on_click=st.session_state.__setitem__,
                            args=(state_key, not chart_open),
                        )
            if chart_open and chart_area is not None:
                with chart_area:
                    show_step_chart(index - 1)
        if note:
            st.caption(note)


@st.cache_data(ttl=3600, show_spinner=False)
def market_catalog():
    with closing(connect()) as db:
        try:
            payload, _ = fetch(db, "https://data.exiledata.dev/poe2/latest/normalized/base_items.min.json",
                               "", 24 * 3600)
            return catalog_items(payload)
        except (ValueError, KeyError, TypeError):
            return {}, {}


@st.cache_data(max_entries=32, show_spinner=False)
def best_ggg_routes(edges, base, capital):
    return ranked_routes(edges, base, capital, max_steps=5, limit=1, by_margin=False)


def show_hourly_chart(label, unit, points, boundary, hours, height, *, show_change=True, heading=None):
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
    date_format = "%d.%m" if hours <= 5 else "%d.%m.%Y"
    first_date = datetime.fromtimestamp(points[0][0], timezone.utc).strftime(date_format)
    last_date = datetime.fromtimestamp(points[-1][0], timezone.utc).strftime(date_format)
    dates = first_date if first_date == last_date else f"{first_date} — {last_date}"
    chart = alt.Chart(alt.Data(values=values)).mark_line(
        color=color, point=alt.OverlayMarkDef(color=color, filled=True),
    ).encode(
        x=alt.X("hour_offset:Q", title=f"{dates} · UTC",
                axis=alt.Axis(values=list(range(0, hours, 1 if hours <= 6 else 3)),
                              titleAnchor="start",
                              labelExpr=f"utcFormat({cutoff * 1000} + datum.value * 3600000, '%H:%M')"),
                scale=alt.Scale(domain=[0, hours], nice=False)),
        order=alt.Order("hour_offset:Q"),
        detail=alt.Detail("segment:N"),
        y=alt.Y("price:Q", title=unit,
                axis=alt.Axis(format=".6~g", tickCount=4),
                scale=alt.Scale(domain=domain, nice=False, zero=False)),
        tooltip=[
            alt.Tooltip("hour_label:N", title="Дата UTC"),
            alt.Tooltip("change:Q", title="От первой цены", format="+.3~%"),
            alt.Tooltip("price:Q", title=unit, format=".10~g"),
        ],
    ).properties(height=height)
    if show_change:
        chart = chart.properties(title=alt.TitleParams(text=title, color=color))
    st.altair_chart(chart, use_container_width=True)


@st.dialog("История цены за 24 часа", width="large")
def show_expanded_price_chart(label, unit, points, boundary):
    show_hourly_chart(label, unit, points, boundary, hours=PRICE_HISTORY_HOURS, height=380)



def refresh_ggg_hours(db, league, contact, now, boundary, hours):
    cutoff = boundary - PRICE_HISTORY_HOURS * 3600
    saved = {row[0] for row in db.execute(
        "SELECT DISTINCT seen FROM stats WHERE source='GGG' AND league=? AND seen>=? AND seen<?",
        (league, cutoff, boundary),
    )}
    pending = [*hours, *(hour for hour in range(hours[-1] - 3600, cutoff - 1, -3600)
                          if hour not in saved)]
    cached_urls = {row["url"] for row in db.execute(
        "SELECT url FROM cache WHERE url LIKE ? AND until>?", (f"{GGG}/%", now)
    )}
    for hour in pending:
        if f"{GGG}/{hour}" in cached_urls:
            continue
        cooldown = db.execute("SELECT until FROM cooldown WHERE host='web.poecdn.com'").fetchone()
        if cooldown and cooldown[0] > now:
            break
        try:
            ggg_hour(db, contact, hour, interval=300 if hour == hours[0] else 3600)
            st.session_state.pop("ggg_flip_error", None)
        except (ValueError, KeyError, TypeError) as exc:
            st.session_state["ggg_flip_error"] = str(exc)
            with db:
                db.execute(
                    "UPDATE cooldown SET until=MAX(until, ?) WHERE host='web.poecdn.com'",
                    (now + 300,),
                )
        break


def ggg_flips(league, contact, auto):
    @st.fragment(run_every=15 if auto else None)
    def refresh():
        with closing(connect()) as db:
            now = int(time.time())
            boundary = now // 3600 * 3600
            hours = [boundary - offset * 3600 for offset in range(1, 4)]
            if auto:
                refresh_ggg_hours(db, league, contact, now, boundary, hours)

            markets = latest_markets(db, league, hours[-1], boundary)
            st.caption("GGG · последние 3 завершённых часа. Для каждой пары используется самый свежий "
                       "час со сделками. Перед флипом сверьте заявки в игре.")
            if error := st.session_state.get("ggg_flip_error"):
                st.warning(f"Ошибка обновления GGG: {error}")
            if not markets:
                st.info("Нет сохранённых часовых данных для этой лиги.")
                return

            names, icons = market_catalog()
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
            label = currency_name(base, names)
            edges = tuple(historical_rates(markets))
            routes = best_ggg_routes(edges, base, capital)
            st.caption(f"Пар в срезах лиги: {len(markets):,}. Поиск по всем парам, до 5 обменов "
                       "с возвратом в валюту расчёта. Сортировка по прибыли, затем по марже. "
                       "Размер шага ограничен объёмом совершённых за час сделок.")
            if not routes:
                st.info("По этим часовым курсам и бюджету прибыльных маршрутов не найдено.")
                return

            final, spent, steps = routes[0]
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

            heading_icon = currency_icon(base, icons)
            heading_currency = f"![](<{heading_icon}>) {label}" if heading_icon else label
            show_route(
                f"{capital} → {final} {heading_currency}",
                [(f"{paid} {currency_name(edge.give, names)}", f"{received} {currency_name(edge.get, names)}")
                 for edge, paid, received in steps],
                f"Расчётная прибыль +{profit} · вложено {spent} · самый ранний час в маршруте {stamp(oldest)}",
                currencies=[(edge.give, edge.get) for edge, _, _ in steps], icons=icons, show_step_chart=step_chart,
                copy_items=[(currency_name(edge.get, names), edge.get) for edge, _, _ in steps],
            )

    refresh()


def theoretical_flips(league, contact):
    with st.expander("Настройки"):
        capital = st.number_input("Стартовый капитал", min_value=1, value=100, step=1)
        max_steps = st.slider("Максимум шагов", 2, 5, 5)
        auto = st.checkbox("Обновлять цены poe.ninja", value=bool(contact), disabled=not contact)
        if not contact:
            st.caption("Чтобы обновлять цены, укажите контакт в боковой панели.")

    @st.fragment(run_every=15 if auto and contact else None)
    def refresh():
        with closing(connect()) as db:
            now = int(time.time())
            if auto and contact:
                due = []
                retry = st.session_state.setdefault("category_retry", {})
                for category in CATEGORIES:
                    cached = db.execute("SELECT until FROM cache WHERE url=?", (ninja_url(league, category),)).fetchone()
                    until = cached[0] if cached else 0
                    if until <= now and retry.get((league, category), 0) <= now:
                        due.append((until, category))
                if due:
                    _, category = min(due, key=lambda item: (item[0], CATEGORIES.index(item[1])))
                    try:
                        ninja_overview(db, contact, league, category)
                    except (ValueError, KeyError, TypeError):
                        retry[league, category] = now + 300

            cutoff = now - 3 * 3600
            edges, names, categories = market_rates(db, league, cutoff)
            if not edges:
                st.info("Ждём котировки." if auto else "Нет сохранённых котировок. Проверьте «Настройки».")
                return

            currencies = sorted({edge.give for edge in edges}, key=lambda key: names.get(key, key))
            with st.expander("Валюта расчёта"):
                base = st.selectbox("Валюта", currencies,
                                    index=currencies.index("exalted") if "exalted" in currencies else 0,
                                    format_func=lambda key: names.get(key, key), label_visibility="collapsed")
            label = names.get(base, base)
            routes = ranked_routes(edges, base, capital, max_steps, limit=1)
            if routes:
                final, _, steps = routes[0]
                show_route(
                    f"{capital} → {final} {label}",
                    [(f"{paid} {names.get(edge.give, edge.give)}",
                      f"{received} {names.get(edge.get, edge.get)}") for edge, paid, received in steps],
                    "Оценка poe.ninja. Перед обменом сверьте цены на бирже.",
                )
                return

            rows = latest_overviews(db, league, cutoff)
            targets = flip_targets(rows, edges, base, capital, 10)
            options = []
            for target in targets:
                direct = target["spend"] + target["profit"]
                alternate = alternative_exit(edges, target["item"], base, target["count"], max_steps - 1)
                payout, legs = alternate if alternate and alternate[0] > direct else (direct, [])
                options.append((payout - target["spend"], target, payout, legs))
            if not options:
                st.info("Подходящего маршрута по сохранённым ценам пока нет.")
                return

            profit, target, payout, legs = max(options, key=lambda item: (item[0], item[1]["turnover"]))
            steps = [(f"До {target['spend']} {label}", f"{target['count']} {target['name']}")]
            if legs:
                steps.extend((f"{paid} {names.get(edge.give, edge.give)}",
                              f"{received} {names.get(edge.get, edge.get)}") for edge, paid, received in legs)
            else:
                steps.append((f"{target['count']} {target['name']}", f"От {payout} {label}"))
            show_route(f"{capital} → {capital + profit} {label}", steps,
                       "Условный маршрут. Выполняйте, только если доступны указанные цены и объём.")

    refresh()


def live_quotes(league, ttl):
    auto = st.checkbox("Читать обновляемый локальный CSV каждые 5 секунд")
    league_key = sha256(league.encode("utf-8")).hexdigest()[:16]
    file = Path(__file__).with_name("incoming") / f"{league_key}.csv"

    @st.fragment(run_every=5 if auto else None)
    def refresh():
        with closing(connect()) as db:
            if auto:
                st.caption(f"Входной файл: {file}")
                try:
                    stat = file.stat()
                    fingerprint = (league, stat.st_mtime_ns, stat.st_size)
                    if fingerprint != st.session_state.get("last_incoming_snapshot"):
                        rows = parse_snapshot(file.read_bytes(), int(time.time()))
                        save_snapshot(db, league, rows, "Локальный CSV")
                        st.session_state["last_incoming_snapshot"] = fingerprint
                except FileNotFoundError:
                    st.info("Ожидается входной файл с котировками.")
                except (OSError, ValueError) as exc:
                    st.error(f"Входной файл временно недоступен: {exc}")
            opportunities(observations(db, league, latest=True), int(time.time()), ttl)

    refresh()


def route_name(base, item):
    return " → ".join([base] + [leg[0].get for leg in item["steps"]])


def flip_observations(results, base, capital):
    best = max(results, key=lambda item: (item["profit"], -item["risk"]))
    lower_risk = min(results, key=lambda item: (item["risk"], -item["profit"]))
    st.write(f"**Максимальная прибыль:** {route_name(base, best)}. "
             f"Капитал {capital} → {capital + best['profit']} {base}, "
             f"золото {best['gold']}, маржа {best['margin']:.1f}%.")
    if lower_risk is not best:
        st.write(f"**Наименьший расчётный риск:** {route_name(base, lower_risk)}. "
                 f"Прибыль +{lower_risk['profit']} {base}, золото {lower_risk['gold']}.")
    q = best["bottleneck"]
    st.write(f"**Что перепроверить:** {q.give} → {q.get}. "
             f"Этот шаг использует {1-best['depth']:.0%} наблюдаемого объёма. "
             f"Самой старой котировке в маршруте {best['age'] // 60} мин.")
    groups = {}
    for item in results:
        groups.setdefault(len(item["steps"]), []).append(item)
    names = {2: "Покупка и обратная продажа", 3: "Треугольный обмен"}
    st.dataframe([
        {"Вид флипа": names.get(steps, f"Обмен в {steps} шага" if steps == 4 else f"Обмен в {steps} шагов"),
         "Прибыльных маршрутов": len(items),
         "Лучшая прибыль": f"+{max(item['profit'] for item in items)} {base}"}
        for steps, items in sorted(groups.items())
    ], hide_index=True)


def opportunities(rows, now, ttl):
    st.subheader("Рекомендации по флипу")
    currencies = sorted({row["give"] for row in rows})
    if not currencies:
        st.info("Для этой лиги пока нет котировок для расчёта. В разделе «Котировки» добавьте покупку и обратную продажу или загрузите CSV.")
        st.caption("Текущие цены и объёмы можно сверить на игровой бирже. В «Статистика API» можно выбрать рынки по обороту.")
        return
    base = st.selectbox("Валюта капитала", currencies)
    left, right = st.columns(2)
    capital = left.number_input("Стартовый капитал", min_value=1, value=10, step=1)
    gold = right.number_input("Бюджет золота", min_value=0, step=1)
    steps = left.slider("Максимум шагов", 2, 5, 3)
    sort = right.selectbox("Сортировка", ["Прибыль", "Риск"])
    threshold = left.number_input("Порог уведомления о прибыли", min_value=1, step=1)
    minutes = right.number_input("Оценка минут на один шаг", min_value=0.0, step=0.5)
    quotes = [Quote(*(row[k] for k in ("give", "get", "pay", "receive", "lots", "gold", "seen", "source")))
              for row in rows if row["lots"] > 0]
    fresh = [quote for quote in quotes if 0 <= now - quote.seen <= ttl]
    st.caption(f"Свежих направлений: {len(fresh)} из {len(quotes)} активных.")
    outgoing = any(quote.give == base for quote in fresh)
    incoming = any(quote.get == base for quote in fresh)
    if not outgoing or not incoming:
        missing = "выхода из капитала и возврата в него" if not outgoing and not incoming else (
            "выхода из капитала" if not outgoing else "возврата в капитал"
        )
        st.info(f"Нет свежей котировки для {missing} ({base}). Добавьте нужное направление в «Котировки».")
        return
    results = scan(fresh, base, capital, gold, now, ttl, steps)
    results.sort(key=(lambda item: (-item["profit"], item["risk"])) if sort == "Прибыль"
                 else (lambda item: (item["risk"], -item["profit"])))
    if not results:
        st.info("По свежим котировкам прибыльных маршрутов с указанными настройками не найдено.")
        exceeds_lot_budget = not any(quote.give == base and quote.pay <= capital and quote.gold <= gold
                                     for quote in fresh)
        if exceeds_lot_budget:
            st.caption("Ни один исходящий лот не помещается в текущий бюджет валюты и золота.")
        else:
            st.caption("Для треугольного флипа нужны три свежих направления, замыкающих маршрут. Проверьте объём лотов, бюджет золота и максимум шагов.")
        return
    flip_observations(results, base, capital)
    signals = sum(item["profit"] >= threshold for item in results)
    if signals:
        st.success(f"Маршрутов с прибылью от {threshold} {base}: {signals}.")
    st.caption("Риск учитывает возраст котировок, долю наблюдаемого объёма и длину маршрута. Меньше — лучше. Золото расходуется отдельно. Промежуточные остатки в прибыль не включаются.")
    for item in results[:30]:
        legs = item["steps"]
        route = route_name(base, item)
        with st.expander(f"{route}  |  +{item['profit']} {base}  |  {item['margin']:.1f}%"):
            st.write(f"Капитал {legs[0][2]} {base} · Золото {item['gold']} · Риск {item['risk']:.2f} · "
                     f"Максимальная доля доступного объёма {(1-item['depth']):.0%}")
            if minutes:
                st.write(f"Оценка времени оборота по вашему вводу: {minutes * len(legs):g} мин.")
            st.dataframe(
                [{"Отдать": f"{paid} {q.give}", "Получить": f"{received} {q.get}",
                  "Цена за лот": f"{q.pay} {q.give} → {q.receive} {q.get}",
                  "Лоты": count, "Доступно лотов": q.lots, "Золото": count*q.gold,
                  "Источник": q.source, "Наблюдение": stamp(q.seen)}
                 for q, count, paid, received in legs], hide_index=True,
            )
    if len(results) > 30:
        st.caption(f"Показано 30 из {len(results)} маршрутов.")


def watch_public_markets(db, league, category):
    st.subheader("Рынки для проверки")
    st.caption("Изменение между двумя сохранёнными наблюдениями. Оборот показывает завершённые торги. Для GGG сортировка по обороту доступна внутри одной валюты объёма.")
    source = st.selectbox("Источник списка", ["poe.ninja", "GGG"])
    market_category = category if source == "poe.ninja" else "Часовой дайджест"
    markets = market_watch(db, league, source, market_category)
    if not markets:
        st.info("Загрузите статистику для выбранного источника и лиги.")
        return
    for row in markets:
        row["volume_unit"] = row["unit"] if source == "poe.ninja" else row["item"]
    units = sorted({row["volume_unit"] for row in markets if row["volume"] is not None})
    order = st.selectbox("Сортировка рынков", ["Свежесть", "Изменение цены", "Оборот"])
    if order == "Оборот":
        if not units:
            st.info("В сохранённых наблюдениях нет оборота.")
            return
        unit = st.selectbox("Валюта оборота", units)
        markets = [row for row in markets if row["volume_unit"] == unit and row["volume"] is not None]
        markets.sort(key=lambda row: row["volume"], reverse=True)
    elif order == "Изменение цены":
        markets.sort(key=lambda row: abs(row["change"]) if row["change"] is not None else -1, reverse=True)
    else:
        markets.sort(key=lambda row: row["seen"], reverse=True)
    st.dataframe([
        {"Предмет или валюта": row["name"], "Цена": row["price"], "Валюта цены": row["unit"],
         "Изменение, %": round(row["change"], 2) if row["change"] is not None else None,
         "Оборот": row["volume"], "Валюта оборота": row["volume_unit"],
         "Время UTC": stamp(row["seen"]),
         "Предыдущее наблюдение": stamp(row["previous_seen"]) if row["previous_seen"] is not None else None,
         "Источник": source}
        for row in markets
    ], hide_index=True)


def public_data(db, league, contact):
    st.subheader("Публичная статистика")
    st.caption("GGG публикует завершённые часовые торги. poe.ninja даёт справочные оценки. Обе статистики исключены из расчёта сделок.")
    category = st.selectbox("Категория poe.ninja", CATEGORIES)
    cursor = st.text_input("Часовой курсор GGG (Unix UTC)", help="Пустое поле загружает первый доступный час. Следующий курсор появится после запроса.")
    left, right = st.columns(2)
    ninja = left.button("Загрузить обзор poe.ninja", disabled=not contact)
    ggg = right.button("Загрузить час GGG", disabled=not contact)
    try:
        if ninja:
            count = ninja_overview(db, contact, league, category)
            st.success(f"Записей в обзоре: {count}.")
        if ggg:
            value = int(cursor) if cursor.strip() else None
            if value is not None and (value <= 0 or value % 3600):
                raise ValueError("Курсор должен быть положительным Unix-временем начала часа.")
            following, count = ggg_hour(db, contact, value)
            st.success(f"Записей по всем лигам: {count}. Следующий курсор: {following}.")
    except (ValueError, KeyError, TypeError) as exc:
        st.error(f"Статистика недоступна: {exc}")
    watch_public_markets(db, league, category)
    rows = db.execute("SELECT * FROM stats WHERE league=? ORDER BY seen DESC LIMIT 1000", (league,)).fetchall()
    if not rows:
        st.info("Для этой лиги пока нет сохранённой статистики.")
        return
    st.dataframe([{"Источник": r["source"], "Категория": r["category"],
                   "Валюта или предмет": r["name"], "Единица цены": r["unit"],
                   "Цена": r["price"], "Объём": r["volume"],
                   "Единица объёма": r["unit"] if r["source"] == "poe.ninja" else r["item"],
                   "Время UTC": stamp(r["seen"]),
                   "Тип времени": "Час торгов" if r["source"] == "GGG" else "Получение обзора"}
                  for r in rows], hide_index=True)
    series = sorted({(r["source"], r["category"], r["item"], r["unit"]) for r in rows})
    selected = st.selectbox("Ряд для графика", series, format_func=lambda value: " · ".join(value))
    points = db.execute(
        "SELECT seen, price FROM stats WHERE league=? AND source=? AND category=? AND item=? AND unit=? "
        "AND price IS NOT NULL ORDER BY seen", (league, *selected),
    ).fetchall()
    if points:
        st.line_chart({"Время UTC": [stamp(p[0]) for p in points],
                       "Цена": [p[1] for p in points]}, x="Время UTC", y="Цена")


def journal(db, league):
    st.subheader("Журнал завершённых сделок")
    with st.form("journal_entry", clear_on_submit=True):
        currency = st.text_input("Валюта расчёта").strip()
        left, right = st.columns(2)
        spent = left.number_input("Фактически потрачено", min_value=1, step=1)
        received = right.number_input("Фактически получено", min_value=0, step=1)
        minutes = left.number_input("Активное время в минутах", min_value=0.1, step=0.1)
        gold = right.number_input("Потрачено золота", min_value=0, step=1)
        note = st.text_input("Описание")
        if st.form_submit_button("Записать сделку"):
            if not currency:
                st.error("Укажите валюту расчёта.")
            else:
                with db:
                    db.execute("INSERT INTO journal(league,currency,spent,received,minutes,gold,seen,note) "
                               "VALUES (?,?,?,?,?,?,?,?)",
                               (league, currency, spent, received, minutes, gold, int(time.time()), note))
                st.success("Сделка записана.")
    rows = db.execute("SELECT * FROM journal WHERE league=? ORDER BY id DESC", (league,)).fetchall()
    currencies = sorted({row["currency"] for row in rows})
    if currencies:
        currency = st.selectbox("Валюта отчёта", currencies)
        filtered = [row for row in rows if row["currency"] == currency]
        profit, rate = hourly([(r["spent"], r["received"], r["minutes"]) for r in filtered])
        left, right = st.columns(2)
        left.metric("Фактическая прибыль", f"{profit} {currency}")
        right.metric("Прибыль за активный час", f"{rate:.2f} {currency}")
        st.dataframe([{"Записано": stamp(r["seen"]), "Потрачено": r["spent"],
                       "Получено": r["received"], "Минут": r["minutes"], "Золото": r["gold"],
                       "Описание": r["note"]} for r in filtered], hide_index=True)


@st.cache_data(ttl=900, show_spinner=False)
def trade_stat_suggestions():
    with closing(connect()) as db:
        for host in ("ru.pathofexile.com", "www.pathofexile.com"):
            try:
                payload, _ = fetch(db, f"https://{host}/api/trade2/data/stats", "", 86400)
                options = stat_suggestions(payload)
                if options:
                    return options
            except (ValueError, KeyError, TypeError):
                continue
    return []


def trade_stat_input():
    label = "Свойства · необязательно"
    initial = ""
    help_text = "По одному свойству на строку. Можно указать только название или добавить число, например здоровье80."
    if not hasattr(st.components, "v2"):
        return st.text_area(label, placeholder="Например, максимум здоровья", help=help_text), {}

    options = stat_suggestions()
    catalog = trade_stat_suggestions()
    options.extend(catalog)
    options.extend(
        {"label": title, "insert": title, "group": "Уникальный предмет"}
        for title, (_, _, name) in trade_base_catalog().items() if name and title == name
    )
    component = st.components.v2.component(
        "market_trade_stat_input",
        html='<label><span></span><textarea rows="4"></textarea></label>'
             '<div class="stat-options" hidden></div><div class="stat-help"></div>',
        css="""
            label { display: block; font-size: .875rem; }
            textarea {
                display: block; box-sizing: border-box; width: 100%; margin-top: .35rem;
                padding: .6rem; font: inherit; color: var(--st-text-color); resize: vertical;
                background: var(--st-secondary-background-color);
                border: 1px solid rgba(128, 128, 128, .45); border-radius: .45rem;
            }
            .stat-options { max-height: 12rem; overflow: auto; margin: .3rem 0; }
            .stat-options button {
                display: block; width: 100%; padding: .35rem .5rem; border: 0;
                background: transparent; color: inherit; text-align: left; cursor: pointer;
            }
            .stat-options button:hover, .stat-options button:focus-visible {
                background: var(--st-secondary-background-color);
            }
            .stat-options small { margin-inline-start: .45rem; opacity: .7; }
            .stat-help { font-size: .8rem; opacity: .75; margin-top: .3rem; }
        """,
        js=r"""
            export default function ({parentElement, data, setStateValue}) {
                const input = parentElement.querySelector('textarea');
                const list = parentElement.querySelector('.stat-options');
                parentElement.querySelector('label span').textContent = data.label;
                parentElement.querySelector('.stat-help').textContent = data.help;
                if (!input.dataset.initialized) {
                    input.value = data.text;
                    input.dataset.initialized = 'true';
                }

                const selected = {...data.selected};

                function activeLine() {
                    const cursor = input.selectionStart;
                    const start = input.value.lastIndexOf('\n', cursor - 1) + 1;
                    const next = input.value.indexOf('\n', cursor);
                    const end = next < 0 ? input.value.length : next;
                    return {start, end, text: input.value.slice(start, end)};
                }

                function normalize(value) {
                    return value.toLocaleLowerCase().replace(/ё/g, 'е').replace(/\s+/g, '');
                }

                function hide() {
                    list.hidden = true;
                    list.replaceChildren();
                }

                function render() {
                    const line = activeLine();
                    const head = line.text.split('|', 1)[0].trim();
                    const query = normalize(head);
                    hide();
                    if (!query || !/\p{L}/u.test(query)) return;
                    const matches = data.options.filter(option => normalize(option.label).includes(query));
                    matches.sort((a, b) => Number(normalize(b.label).startsWith(query))
                        - Number(normalize(a.label).startsWith(query)) || a.label.localeCompare(b.label, 'ru'));
                    if (!matches.length) return;
                    list.append(...matches.map(option => {
                        const button = document.createElement('button');
                        button.type = 'button';
                        button.textContent = option.label;
                        if (option.group) {
                            const group = document.createElement('small');
                            group.textContent = option.group;
                            button.append(group);
                        }
                        button.onpointerdown = event => event.preventDefault();
                        button.onclick = () => {
                            const current = activeLine();
                            const separator = current.text.indexOf('|');
                            const suffix = separator === -1 ? ' ' : ' ' + current.text.slice(separator);
                            const replacement = option.insert + suffix;
                            if (option.id) selected[normalize(option.insert)] = option.id;
                            else delete selected[normalize(option.insert)];
                            input.setRangeText(replacement, current.start, current.end, 'end');
                            setStateValue('selected', {...selected});
                            setStateValue('text', input.value);
                            hide();
                            input.focus();
                        };
                        button.onkeydown = event => {
                            if (event.key === 'Escape') {
                                event.preventDefault();
                                input.focus();
                                hide();
                            }
                        };
                        return button;
                    }));
                    list.hidden = false;
                }

                input.oninput = () => {
                    setStateValue('text', input.value);
                    render();
                };
                input.onclick = render;
                input.onkeydown = event => {
                    if (event.key === 'Escape') hide();
                    if (event.key === 'ArrowDown' && !list.hidden) {
                        event.preventDefault();
                        list.querySelector('button')?.focus();
                    }
                };
                input.onblur = event => {
                    if (!list.contains(event.relatedTarget)) hide();
                };
            }
        """,
    )
    key = "market-trade-stat-input"
    state = st.session_state.get(key, {})
    result = component(
        key=key,
        data={"label": label, "text": state.get("text", initial), "selected": state.get("selected", {}),
              "help": help_text if catalog else help_text + " Сейчас доступны подсказки для распространённых свойств.",
              "options": options},
        default={"text": initial, "selected": {}},
        on_text_change=lambda: None,
        on_selected_change=lambda: None,
    )
    return initial if result.text is None else result.text, result.selected or {}


@st.cache_data(ttl=900, show_spinner=False)
def fetch_trade_base_catalog():
    titles = {}
    with closing(connect()) as db:
        for host in ("www.pathofexile.com", "ru.pathofexile.com"):
            try:
                payload, _ = fetch(db, f"https://{host}/api/trade2/data/items", "", 86400)
                for title, option in trade_base_options(payload, host).items():
                    titles.setdefault(title, option)
            except (ValueError, KeyError, TypeError):
                continue
    return titles


def trade_base_catalog():
    titles = {}
    for title, (base, host, *item_names) in fetch_trade_base_catalog().items():
        titles[title] = (base, host, item_names[0] if item_names else None)
    return titles


def trade_base_input():
    label = "База или уникальный предмет · необязательно"
    placeholder = "Например, золотое кольцо или Gold Ring"
    if not hasattr(st.components, "v2"):
        return st.text_input(label, placeholder=placeholder)

    titles = dict.fromkeys([*KNOWN_TRADE_BASES, *KNOWN_TRADE_BASES.values(), *trade_base_catalog()])
    component = st.components.v2.component(
        "market_trade_base_input",
        html='<label><span></span><input type="text" autocomplete="off"></label>'
             '<div class="base-options" hidden></div>',
        css="""
            label { display: block; font-size: .875rem; }
            input {
                display: block; box-sizing: border-box; width: 100%; margin-top: .35rem;
                padding: .6rem; font: inherit; color: var(--st-text-color);
                background: var(--st-secondary-background-color);
                border: 1px solid rgba(128, 128, 128, .45); border-radius: .45rem;
            }
            .base-options { max-height: 12rem; overflow: auto; margin: .25rem 0; }
            button {
                display: block; width: 100%; padding: .35rem .5rem; border: 0;
                background: transparent; color: inherit; text-align: left; cursor: pointer;
            }
            button:hover, button:focus-visible { background: var(--st-secondary-background-color); }
        """,
        js=r"""
            export default function ({parentElement, data, setStateValue}) {
                const input = parentElement.querySelector('input');
                const list = parentElement.querySelector('.base-options');
                parentElement.querySelector('label span').textContent = data.label;
                input.placeholder = data.placeholder;
                if (!input.dataset.initialized) {
                    input.value = data.text;
                    input.dataset.initialized = 'true';
                }
                const normalize = value => value.toLocaleLowerCase().replace(/ё/g, 'е').replace(/\s+/g, '');
                function hide() {
                    list.hidden = true;
                    list.replaceChildren();
                }
                function render() {
                    const query = normalize(input.value);
                    hide();
                    if (!query) return;
                    const matches = data.titles.filter(title => normalize(title).includes(query));
                    matches.sort((a, b) => Number(normalize(b).startsWith(query))
                        - Number(normalize(a).startsWith(query)) || a.localeCompare(b, 'ru'));
                    if (!matches.length) return;
                    list.append(...matches.map(title => {
                        const button = document.createElement('button');
                        button.type = 'button';
                        button.textContent = title;
                        button.onpointerdown = event => event.preventDefault();
                        button.onclick = () => {
                            input.value = title;
                            setStateValue('text', title);
                            hide();
                            input.focus();
                        };
                        button.onkeydown = event => {
                            if (event.key === 'Escape') {
                                event.preventDefault();
                                input.focus();
                                hide();
                            }
                        };
                        return button;
                    }));
                    list.hidden = false;
                }
                input.oninput = () => {
                    setStateValue('text', input.value);
                    render();
                };
                input.onclick = render;
                input.onblur = event => {
                    if (!list.contains(event.relatedTarget)) hide();
                };
                input.onkeydown = event => {
                    if (event.key === 'Escape') hide();
                    else if (event.key === 'ArrowDown' && !list.hidden) {
                        event.preventDefault();
                        list.querySelector('button')?.focus();
                    }
                };
            }
        """,
    )
    key = "market-trade-base-input"
    result = component(
        key=key,
        data={"label": label, "placeholder": placeholder, "titles": list(titles),
              "text": st.session_state.get(key, {}).get("text", "")},
        default={"text": ""},
        on_text_change=lambda: None,
    )
    return result.text or ""


def build_trade_search(db, league):
    with st.expander("Составить поиск предмета"):
        with st.form("rare_trade_search"):
            category = st.selectbox("Тип предмета", ITEM_CATEGORIES)
            base_text = trade_base_input()
            text, selected_stats = trade_stat_input()
            submitted = st.form_submit_button("Создать ссылку")
        if submitted:
            st.session_state.pop("built_trade_search", None)
            try:
                item_catalog = trade_base_catalog()
                base_type, host, unique_name = resolve_trade_base(base_text, item_catalog)
                unique_items = {stat_key(title): item for title, item in item_catalog.items() if item[2]}
                stat_lines = []
                for line in text.splitlines():
                    unique = unique_items.get(stat_key(line))
                    if unique is None:
                        stat_lines.append(line)
                        continue
                    item_base, item_host, item_name = unique
                    if unique_name and (unique_name, host) != (item_name, item_host):
                        raise ValueError("Для одного поиска выбери только один уникальный предмет.")
                    comparable_base, _, _ = resolve_trade_base(item_base, item_catalog)
                    if base_type and comparable_base and stat_key(base_type) != stat_key(comparable_base):
                        raise ValueError("Уникальный предмет не соответствует выбранной базе.")
                    base_type, host, unique_name = item_base, item_host, item_name

                bounds_by_name = parse_trade_stats("\n".join(stat_lines), selected_stats)
                ids = {name: selected_stats.get(name) or trade_stat_id(name) for name in bounds_by_name}
                catalog = {}
                for name, stat_id in ids.items():
                    if stat_id is not None:
                        continue
                    stat_host = "ru.pathofexile.com" if re.search("[а-яё]", name) else "www.pathofexile.com"
                    if stat_host not in catalog:
                        url = f"https://{stat_host}/api/trade2/data/stats"
                        try:
                            data, _ = fetch(db, url, "", 86400)
                        except (ValueError, KeyError, TypeError):
                            cached = db.execute("SELECT body FROM cache WHERE url = ?", (url,)).fetchone()
                            if not cached or not cached[0]:
                                raise ValueError(f"Каталог PoE 2 Trade недоступен. Укажи ID свойства «{name}».") from None
                            data = json.loads(cached[0])
                        catalog[stat_host] = catalog_stat_ids(data)
                    names = catalog[stat_host]
                    matches = names.get(f"explicit:{name}") or names.get(name, set())
                    if len(matches) != 1:
                        raise ValueError(f"Не удалось однозначно сопоставить «{name}». Укажи точное название или ID.")
                    ids[name] = next(iter(matches))
                filters = {ids[name]: bounds for name, bounds in bounds_by_name.items()}
                if len(filters) != len(bounds_by_name):
                    raise ValueError("Одно и то же свойство указано дважды.")
                link = rare_trade_url(league, ITEM_CATEGORIES[category], filters, base_type, unique_name=unique_name)
                st.session_state["built_trade_search"] = league, link
            except ValueError as exc:
                st.error(str(exc))
        generated = st.session_state.get("built_trade_search")
        if generated and generated[0] == league:
            st.link_button("Открыть результаты на PoE 2 Trade", generated[1])
            st.code(generated[1], language=None, wrap_lines=True)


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
    if previous_check is not None:
        st.rerun()


def choose_market_league(db):
    catalog = [row["name"] for row in db.execute("SELECT name FROM leagues ORDER BY rowid")]
    saved = [row["league"] for row in db.execute(
        "SELECT league FROM stats WHERE source='GGG' GROUP BY league ORDER BY MAX(seen) DESC, league"
    )]
    latest = catalog[0] if catalog else "Standard"
    leagues = list(dict.fromkeys([*catalog, *saved, "Standard", "Hardcore"]))
    selected = st.sidebar.selectbox(
        "Лига", [None, *leagues], key="market_league_choice",
        format_func=lambda league: f"{latest} · авто" if league is None else league,
    )
    return latest if selected is None else selected


def craft_translations(db):
    texts = []
    for host in ("www.pathofexile.com", "ru.pathofexile.com"):
        row = db.execute("SELECT body FROM cache WHERE url = ?",
                         (f"https://{host}/api/trade2/data/stats",)).fetchone()
        try:
            groups = json.loads(row[0])["result"] if row else ()
            texts.append({entry["id"]: entry["text"] for group in groups for entry in group["entries"]
                          if entry["type"] == "explicit"})
        except (ValueError, KeyError, TypeError):
            return {}
    english, russian = texts
    return {mod_key(label): russian[stat_id] for stat_id, label in english.items() if stat_id in russian}


def show_craft_value(item, pool_key, pool, pools, translations, labels, state, actions, step_key, guide_set):
    with st.expander("Стоит ли докрафчивать?", expanded=True):
        tier_mode = st.checkbox("Успех — только T1", value=True, key=f"craft-value-tier-{step_key}")
        references = matching_references(item.item_class, pool, state.mods, actions, tier_mode, guide_set)
        choice = st.selectbox(
            "Эталон эндгейм-билда", ["auto", *references, "clipboard"],
            format_func=lambda entry: {
                "auto": "Подобрать автоматически", "clipboard": "Вставить предмет из билда",
            }[entry] if isinstance(entry, str) else entry.name,
            key=f"craft-reference-{step_key}",
        )
        reference = (references[0] if references else None) if choice == "auto" else choice
        if reference is None:
            st.info("Для этого типа экипировки встроенного эталона пока нет. Можно вставить предмет из своего билда.")
            return
        if reference == "clipboard":
            copied = st.text_area("Текст предмета из билда", key=f"craft-reference-item-{step_key}",
                                  help="Подойдёт полный текст экипировки из гайда, PoB или игры.")
            if not copied.strip():
                return
            try:
                benchmark = parse_item(copied)
            except ValueError as exc:
                st.info(str(exc))
                return
            if pool_key not in pool_options(benchmark, pools, load_pool_classes()):
                st.info("Для сравнения нужен предмет с тем же пулом модификаторов.")
                return
            matches = list(grouped_mod_matches(benchmark.affixes, pool, translations))
            unresolved = [line for line, options in matches if len(options) != 1]
            if unresolved:
                st.caption("Требуют уточнения в эталоне · " + "; ".join(unresolved))
            targets = {options[0] for _, options in matches if len(options) == 1}
        else:
            targets = build_targets(reference, item.item_class, pool)
            st.link_button(reference.name, reference.url)
        if not targets:
            st.info("В эталоне пока нет распознанных явных свойств, пригодных для сравнения.")
            return
        present = targets.intersection(state.mods)
        missing = targets - present
        st.caption("Совпадают группы · " + ("; ".join(sorted({labels[key] for key in present})) or "—"))
        if not missing:
            st.info("Все распознанные целевые группы уже есть. Этот бросок может добавить другие свойства.")
            return (None, 0)
        action, chance = recommend_action(actions, missing, tier_mode)
        reachable = reachable_targets(action[2], missing, tier_mode)
        if reachable:
            st.caption("Цели этого шага · " + "; ".join(sorted({labels[key].replace("#% ", "").replace("# ", "") for key in reachable})))
        if chance is None:
            st.info("Для выбора лучшего способа и расчёта окупаемости нужны веса исходов этой базы.")
            return action, None
        if not chance:
            st.warning("Ни один из рассчитанных способов не даёт целевого свойства на этом шаге.")
            return None, 0
        currency = action[0]
        st.success(f"{currency} · шанс на цель {chance:.2%}")
        st.caption("Укажи цены сопоставимых лотов в Сферах возвышения.")
        current_col, cost_col = st.columns(2)
        hit_col, miss_col = st.columns(2)
        current = current_col.number_input("Цена предмета сейчас", min_value=0.0, value=None, key=f"craft-value-current-{step_key}")
        cost = cost_col.number_input("Стоимость шага с оменом, если нужен", min_value=0.0, value=None,
                                     key=f"craft-value-cost-{step_key}-{currency}")
        hit = hit_col.number_input("Цена после успеха", min_value=0.0, value=None,
                                   key=f"craft-value-hit-{step_key}")
        miss = miss_col.number_input("Цена после промаха", min_value=0.0, value=None,
                                     key=f"craft-value-miss-{step_key}")
        if any(value is None for value in (current, cost, hit, miss)):
            st.link_button("Посмотреть цены на PoE 2 Trade", "https://ru.pathofexile.com/trade2")
            return action, chance
        gain = step_value(chance, current, hit, miss, cost)
        if gain > 0.000001:
            st.success(f"Докрафчивать · ожидаемый выигрыш {gain:+.2f} Сферы возвышения.")
        else:
            st.warning(f"Остановиться · ожидаемое изменение {gain:+.2f} Сферы возвышения.")
        st.caption(f"Шанс успеха {chance:.2%}. Оценка сравнивает один бросок с продажей предмета сейчас "
                   "и опирается на введённые цены.")
        return action, chance


def show_craft_calculator(db, league):
    st.subheader("Калькулятор крафта")
    default_patch = patch_for_league(league)
    if default_patch:
        patch = default_patch
    else:
        patch = st.text_input("Патч гайдов", key=f"craft-guide-patch-{league}", placeholder="Например, 1.0").strip()
    if st.button("Обновить эталоны", disabled=not PATCH.fullmatch(patch)):
        with st.spinner("Загружаем гайды Mobalytics"):
            try:
                guides = refresh_guides(db, league, patch)
            except ValueError as exc:
                st.warning(f"{exc} Сохранённая подборка осталась доступна.")
            else:
                st.success(f"Загружено гайдов: {len(guides)}.")
    with st.form("craft_guide_url"):
        address = st.text_input("Ссылка на гайд Mobalytics")
        add_guide = st.form_submit_button("Добавить гайд", disabled=not PATCH.fullmatch(patch))
    with st.expander("Найти гайд по названию"):
        with st.form("craft_guide_search"):
            query = st.text_input("Название гайда или билда")
            search = st.form_submit_button("Найти на Mobalytics", disabled=not PATCH.fullmatch(patch))
        search_key = f"craft-guide-search-{league}-{patch}"
        if search:
            st.session_state.pop(search_key, None)
            with st.spinner("Ищем гайд в каталоге"):
                try:
                    results, warning = search_guides(db, league, patch, query)
                except ValueError as exc:
                    st.warning(str(exc))
                else:
                    st.session_state[search_key] = query.strip(), results, warning
        if saved_search := st.session_state.get(search_key):
            term, results, warning = saved_search
            if warning:
                st.caption(warning)
            if results:
                chosen = st.selectbox("Найденные гайды", results, format_func=lambda entry: entry[0],
                                      key=f"{search_key}-{term}")
                if st.button("Добавить найденный гайд", key=f"{search_key}-add"):
                    address = chosen[1]
                    add_guide = True
            else:
                st.info("В доступной подборке совпадений нет.")
            if warning or not results:
                params = urlencode({"q": f"site:mobalytics.gg/poe-2 {term}"})
                st.link_button("Поиск по Mobalytics в браузере", f"https://www.google.com/search?{params}")
    blocked_key = f"craft-guide-denied-{league}-{patch}"
    if add_guide:
        st.session_state.pop(blocked_key, None)
        with st.spinner("Загружаем гайд Mobalytics"):
            try:
                guide = add_guide_by_url(db, league, patch, address)
            except GuideAccessDenied:
                st.session_state[blocked_key] = address.strip()
            except ValueError as exc:
                st.warning(str(exc))
            else:
                st.success(f"Гайд добавлен: {guide.name}")
    if blocked_address := st.session_state.get(blocked_key):
        st.warning("Mobalytics отклонил запрос калькулятора (HTTP 403). Гайд можно добавить из текста.")
        st.link_button("Открыть гайд в браузере", blocked_address)
        with st.form("craft_guide_text"):
            guide_text = st.text_area(
                "Текст гайда",
                help="Вставь название с патчем первой строкой, затем рекомендации по экипировке с названиями слотов.",
            )
            pasted = st.form_submit_button("Добавить из текста")
        if pasted:
            try:
                guide = add_guide_from_text(db, league, patch, blocked_address, guide_text)
            except ValueError as exc:
                st.warning(str(exc))
            else:
                st.session_state.pop(blocked_key, None)
                st.session_state["craft_guide_added"] = guide.name
                st.rerun()
    if name := st.session_state.pop("craft_guide_added", None):
        st.success(f"Гайд добавлен: {name}")
    version, updated, guide_set = saved_guides(db, league, patch)
    updated_label = datetime.fromtimestamp(updated).strftime("%d.%m.%Y %H:%M") if updated else "встроенная подборка"
    st.caption(f"Эталоны · {league} · патч {version} · {updated_label}")
    if patch and version != patch:
        st.caption("Пока используется подборка для другого патча.")
    with st.form("craft_calculator"):
        clipboard = st.text_area("Текст предмета из игры", height=215,
                                 help="Наведи курсор на предмет в игре, нажми Ctrl+C и вставь сюда весь текст.")
        if st.form_submit_button("Разобрать предмет", type="primary"):
            st.session_state["craft_clipboard"] = clipboard
            st.session_state.pop("craft_preview", None)
    text = st.session_state.get("craft_clipboard")
    if text is None:
        return
    try:
        item = parse_item(text)
    except ValueError as exc:
        st.error(str(exc))
        return
    level = f" · уровень предмета {item.level}" if item.level else ""
    map_tier = f" · тир {item.map_tier}" if item.map_tier else ""
    st.text(f"{item.name} · {RARITY_LABELS[item.rarity]}{level}{map_tier}")
    if item.blocked:
        st.info("Для этого предмета обычные сферы крафта недоступны.")
        return
    pools = load_pools()
    candidates = pool_options(item, pools, load_pool_classes())
    if not candidates:
        st.info("Для этой базы пока нет проверенного каталога исходов.")
        st.link_button("Открыть Craft of Exile", "https://beta.craftofexile.com/?game=poe2")
        return
    clipboard_key = sha256(text.encode()).hexdigest()[:16]
    pool_key = candidates[0] if len(candidates) == 1 else st.selectbox(
        "Пул модификаторов базы", candidates, index=None, key=f"craft-base-{clipboard_key}",
        help="У этого класса несколько вариантов базы с разными модификаторами. Выбери вариант своего предмета.",
    )
    if pool_key is None:
        return
    pool = pools[pool_key]

    with st.expander("Исходный предмет"):
        st.text(text)
    translations = craft_translations(db)
    sides = {"PREFIX": "Префикс", "SUFFIX": "Суффикс"}
    mods = {mod_id(mod): mod for mod in pool}
    labels = {key: translations.get(mod_key(mod["name"])) or mod_label(mod["name"]) for key, mod in mods.items()}
    max_affixes = 6
    if item.item_class == "Tablet":
        choices = (3, 4) if item.rarity == "rare" else (2, 3, 4)
        max_affixes = st.selectbox("Лимит свойств скрижали", choices, key=f"craft-tablet-limit-{clipboard_key}",
                                  help="2 — без пассивов Атласа, 3 — Reverse Transcription, "
                                       "4 — с дополнительным Partial Translation.")
    if item.item_class in {"Jewel", "Abyss Jewel"}:
        max_affixes = 4
    item_key = sha256(f"{clipboard_key}:{pool_key}:{max_affixes}".encode()).hexdigest()[:16]
    saved = st.session_state.get("craft_preview")
    preview_key, history = saved if isinstance(saved, tuple) and len(saved) == 2 else (None, [])
    if preview_key != item_key:
        history = []
    rare_limit = 2 if item.item_class in {"Jewel", "Abyss Jewel", "Tablet"} else 3
    if history:
        state = history[-1][1]
    else:
        found = []
        for index, (line, options) in enumerate(grouped_mod_matches(item.affixes, pool, translations)):
            if len(options) == 1:
                found.append(options[0])
            else:
                choice = st.selectbox(
                    f"Уточни свойство «{line}»", options or list(mods), index=None,
                    format_func=lambda key: f"{sides[mods[key]['type']]} · {labels[key]}",
                    key=f"craft-match-{item_key}-{index}",
                )
                found.append(choice)
        if None in found:
            st.info("Уточни свойства, чтобы исключить их группы из броска.")
            return
        limit = 1 if item.rarity == "magic" else rare_limit
        if (len(found) > max_affixes or len(found) != len(set(found)) or any(
                sum(mods[key]["type"] == side for key in found) > limit for side in sides)
                or (item.rarity != "normal" and not found)):
            st.warning("Набор свойств не совпадает с лимитами предмета. Сверь исходный текст и выбранные свойства.")
            return
        state = CraftState(item.rarity, item.level, tuple(found), item.item_class, rare_limit, max_affixes, item.map_tier)

    st.markdown(f"**Текущее состояние · {RARITY_LABELS[state.rarity]}**")
    for side, plural in (("PREFIX", "Префиксы"), ("SUFFIX", "Суффиксы")):
        names = [labels[key] for key in state.mods if mods[key]["type"] == side]
        st.text(f"{plural} · " + ("; ".join(names) if names else "—"))
    if (state.rarity == "normal" and state.item_class not in MAGIC_ONLY
            and state.max_affixes >= 4):
        st.caption("Сфера алхимии сразу создаёт редкий предмет с четырьмя случайными свойствами.")
    if history:
        with st.expander("Шаги предпросмотра"):
            for index, (description, _) in enumerate(history, start=1):
                st.text(f"{index}. {description}")
            if st.button("Отменить последний шаг"):
                st.session_state["craft_preview"] = item_key, history[:-1]
                st.rerun()

    actions = [(name, rarity, roll_pool(pool, state, rarity, floor, side))
               for name, rarity, floor, side in available_actions(state)]
    actions = [(name, rarity, outcomes) for name, rarity, outcomes in actions if outcomes]
    if not actions:
        st.info("Для добавления нового свойства нет доступных исходов.")
        return
    step_key = f"{item_key}-{len(history)}"
    recommendation = show_craft_value(item, pool_key, pool, pools, translations, labels, state, actions, step_key, guide_set)
    if recommendation is None:
        action, chance = recommend_action(actions, mods.keys(), t1_only=True)
        if chance:
            st.success(f"{action[0]} · шанс на любой T1 {chance:.2%}")
        elif chance is not None:
            st.info("На этом шаге ни один из рассчитанных способов не даёт T1.")
    else:
        action, chance = recommendation
        if action is None:
            return
    currency, rarity, outcomes = action
    weighted = chance is not None
    if not weighted:
        st.caption(f"Предпросмотр · {currency}. Для этого пула известны исходы, а их веса недоступны.")
    weight_sum = sum(weight or 0 for _, _, weight in outcomes)
    rows = []
    for mod, tiers, weight in outcomes:
        row = {"Свойство": labels[mod_id(mod)], "Тип": sides[mod["type"]]}
        if weighted:
            row["Шанс"] = 100 * weight / weight_sum
        elif state.item_class not in ATLAS_CLASSES:
            row["Тиры"] = ", ".join(f"T{tier['tier']}" for tier in tiers)
        rows.append(row)
    st.dataframe(rows, column_config={"Шанс": st.column_config.NumberColumn(format="%.2f %%")}, hide_index=True)
    options = [
        (mod_id(mod), tier["tier"], tier["weight"])
        for mod, tiers, _ in outcomes for tier in sorted(tiers, key=lambda value: value["tier"])
    ]
    result = st.selectbox(
        "Выбери исход для предпросмотра", options, index=None,
        format_func=lambda option: (
            f"{labels[option[0]]} · {sides[mods[option[0]]['type']]}"
            + (f" · T{option[1]}" if state.item_class not in ATLAS_CLASSES else "")
            + (f" · {option[2] / weight_sum:.2%}" if weighted else "")
        ),
        key=f"craft-result-{step_key}-{currency}",
    )
    if st.button("Посмотреть следующий шаг", disabled=result is None) and result is not None:
        key, tier, _ = result
        description = f"{currency} → {labels[key]}" + (f" · T{tier}" if state.item_class not in ATLAS_CLASSES else "")
        st.session_state["craft_preview"] = item_key, [*history, (description, apply_outcome(state, rarity, key))]
        st.rerun()
    st.caption((
        "Шансы приблизительные: вес исхода делится на общий вес доступных исходов. "
        "Снимок весов от 07.12.2026. " if weighted else
        "[Каталог исходов ExileDB](https://exiledb.com/mods) · [Реликвии PoE2DB](https://poe2db.tw/us/Relics). "
    ) +
        "Предпросмотр применяет выбранный результат только к копии. "
        "[Craft of Exile](https://beta.craftofexile.com/?game=poe2) · "
        "[Данные весов, CC BY-NC-SA 4.0](https://github.com/solven-eu/craft_simulator/blob/master/docs/sources.md)"
    )


def main(db):
    st.markdown(
        '<header class="scanner-heading"><h1>PoE 2 Market Scanner</h1></header>',
        unsafe_allow_html=True,
    )
    saved_tab = st.query_params.get("tab")
    tabs = {"flip": "Flip", "market": "Market", "craft": "Калькулятор крафта"}
    tab = saved_tab if saved_tab in tabs else "flip"
    if saved_tab != tab:
        st.query_params["tab"] = tab
    with st.sidebar:
        for key, label in tabs.items():
            st.button(
                label,
                key=f"market-nav-{key}",
                type="primary" if key == tab else "secondary",
                use_container_width=True,
                on_click=st.query_params.__setitem__,
                args=("tab", key),
            )
    if tab == "craft":
        refresh_league_catalog()
        show_craft_calculator(db, choose_market_league(db))
        return
    st.sidebar.header("Рынок")
    refresh_league_catalog()
    league = choose_market_league(db)
    auto = st.sidebar.checkbox("Автообновление GGG", value=True,
                               help="Автоматически загружать часовые срезы GGG.")
    if tab == "flip":
        ggg_flips(league, "", auto)
    else:
        build_trade_search(db, league)
        ggg_history(league, "", auto)


st.set_page_config(page_title="PoE 2 Market Scanner", layout="wide")
style = Path(__file__).with_name("style.css").read_text(encoding="utf-8-sig")
background = Path(__file__).with_name("mountain-village.webp")
if background.is_file():
    encoded = base64.b64encode(background.read_bytes()).decode("ascii")
    style += f'\n:root {{ --scanner-background: url("data:image/webp;base64,{encoded}"); }}'
st.markdown(f"<style>{style}</style>", unsafe_allow_html=True)
with closing(connect()) as database:
    main(database)
