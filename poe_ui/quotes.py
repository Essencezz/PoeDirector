import time
from contextlib import closing
from pathlib import Path
from hashlib import sha256
import streamlit as st
from engine import Quote, hourly, scan
from sources import CATEGORIES, ggg_hour, ninja_overview, ninja_url, stamp
from storage import connect
from watchlist import market_watch
from theoretical import (
    alternative_exit,
    flip_targets,
    latest_overviews,
    market_rates,
    ranked_routes,
)
from snapshot import CSV_HEADER, parse_snapshot, save_snapshot
from .routes import show_route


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
    file = Path(__file__).resolve().parent.parent / "incoming" / f"{league_key}.csv"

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
