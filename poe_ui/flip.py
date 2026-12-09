import json
import time
from contextlib import closing, nullcontext
from pathlib import Path
import streamlit as st
from storage import connect, preference, save_preference
from ggg_flips import (
    DIVINE_ORB,
    PRICE_HISTORY_HOURS,
    ROUTE_VOLUME_SHARE,
    currency_icon,
    currency_name,
    route_market_history,
    route_price_history,
)
from currency_picker import pick_currency
from theoretical import (
    RISK_WEIGHTS, break_even_step, ranked_routes, replay_route, route_risk_level, route_stability, step_gold_costs,
)
from .routes import gold_coin_url, show_exchange_card
from .market_data import market_catalog
from .charts import show_hourly_chart
from .refresh import history_revision, poll_history


@st.cache_data(max_entries=32, show_spinner=False)
def best_ggg_routes(edges, base, capital, max_steps=5, by_margin=False, gold_budget=None,
                    gold_fees=None, optimal=False, history=None, by_gold=False):
    return ranked_routes(edges, base, capital, max_steps=max_steps, by_margin=by_margin,
                         gold_budget=gold_budget, gold_fees=gold_fees, capital_variation=15, optimal=optimal, history=history, by_gold=by_gold)


@st.cache_data(show_spinner=False)
def _gold_fee_catalog():
    path = Path(__file__).resolve().parents[1] / "currency_gold_fees.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _route_label(index, route, names, base_label):
    final, spent, steps = route
    profit = final - spent
    margin = profit / spent if spent else 0.0
    chain = " → ".join(
        currency_name(item, names)
        for item in (steps[0][0].give, *(edge.get for edge, _, _ in steps))
    )
    return f"#{index + 1} · {chain} · {spent:,} {base_label} → {final:,} {base_label} ({margin:+.1%})".replace(",", " ")


def _route_gold_label(steps, gold_fees):
    costs = step_gold_costs(steps, gold_fees)
    known = [cost for cost in costs if cost is not None]
    if not known:
        return "Нет ставок"
    suffix = "+" if len(known) < len(costs) else ""
    return f"{sum(known):,}{suffix}".replace(",", " ")


RISK_LABELS = ("Низкий риск", "Умеренный риск", "Средний риск", "Высокий риск")


ROUTE_CHECK_HOURS = 4


def _route_review(steps, names, gold_fees, gold_budget, history):
    path = [edge for edge, _, _ in steps]
    spent = steps[0][1]
    profit = steps[-1][2] - spent
    profitable, _ = route_stability(path, spent, history, gold_budget=gold_budget, gold_fees=gold_fees)
    level = route_risk_level(steps)
    volatility_weight = RISK_WEIGHTS[level]
    stability_weight = (1 + profitable) / (1 + len(history))
    score = f"{profit * float(volatility_weight) * stability_weight:,.2f}".replace(",", " ").replace(".", ",")
    risk_detail = f"Оценка {score} с учётом риска и прибыли за прошлые часы"

    notes = []
    costs = step_gold_costs(steps, gold_fees)
    if all(cost is not None for cost in costs) and (gold := sum(costs)) > 0:
        yield_text = f"{profit * 10000 / gold:,.2f}".replace(",", " ").replace(".", ",")
        notes.append(f"Прибыль на 10 000 золота · {yield_text} {currency_name(path[-1].get, names)}")
    elif any(cost is None for cost in costs):
        notes.append("Для некоторых обменов комиссия неизвестна")
    return RISK_LABELS[level], risk_detail, notes


def pick_flip_route(routes, names, icons, base, base_label, gold_fees, *, key, history, gold_budget=None,
                    offset=0, active_index=None, active_open=True, show_title=True, following=False, open_token=None, on_start=None):
    gold_labels = [_route_gold_label(route[2], gold_fees) for route in routes]
    if not hasattr(st.components, "v2"):
        chosen = st.radio(
            "Варианты маршрутов",
            options=list(range(len(routes))),
            format_func=lambda i: f"{_route_label(i, routes[i], names, base_label)} · Золото: {gold_labels[i]}",
            horizontal=False,
            key=key,
        )
        if active_index is not None and st.button("Завершить следование", key=f"{key}-release"):
            return "release"
        return chosen if not following and active_index is None and st.button("Следовать маршруту", key=f"{key}-follow") else None

    component = st.components.v2.component(
        "flip_route_picker",
        html='<div class="route-picker"><div class="route-picker-title"></div><div class="route-picker-list"></div></div>',
        css="""
            .route-picker { display: flex; flex-direction: column; gap: .45rem; margin: 0; container-type: inline-size; }
            .route-picker-title { font-size: .875rem; color: var(--st-text-color); }
            .route-picker-list { display: flex; flex-direction: column; gap: .45rem; }
            .route-item {
                background: #20232b; border: 1px solid #383c46; border-radius: .65rem;
            }
            .route-item:hover { border-color: #575f6d; }
            .route-option {
                display: flex; align-items: center; justify-content: space-between; gap: .75rem; flex-wrap: wrap;
                width: 100%; padding: .6rem .85rem; text-align: left; cursor: pointer;
                color: var(--st-text-color); font: inherit;
                background: transparent; border: 0; border-radius: .65rem;
            }
            .route-option[aria-expanded="true"] { background: #282e39; border-radius: .6rem .6rem 0 0; }
            .route-chain { display: flex; align-items: center; gap: .35rem; flex-wrap: wrap; min-width: 0; }
            .route-rank { color: #b1b5c0; font-weight: 650; margin-inline-end: .2rem; font-variant-numeric: tabular-nums; }
            .route-chain img { width: 28px; height: 28px; object-fit: contain; display: block; flex-shrink: 0; }
            .route-arrow { color: #efb571; font-weight: 700; }
            .route-badge {
                padding: .15rem .45rem; border-radius: .35rem;
                background: #2c303a; font-size: .8rem; color: #f2f0ec;
            }
            .route-metrics {
                display: inline-flex; align-items: center; gap: .4rem;
                margin-inline-start: auto; white-space: nowrap; font-variant-numeric: tabular-nums;
            }
            .route-amount { display: inline-flex; align-items: center; gap: .25rem; }
            .route-profit { color: #8fdbb2; font-weight: 700; }
            .route-metrics img { width: 20px; height: 20px; object-fit: contain; }
            .route-risk { font-size: .8rem; color: #e7cbab; white-space: normal; }
            .route-gold { display: inline-flex; align-items: center; gap: .25rem; color: #f6c58d; font-size: .9rem; }
            .route-margin { color: #b1b5c0; font-size: .9rem; }
            .route-details {
                margin: 0; padding: .8rem 1rem;
                border-top: 1px solid #383c46;
            }
            .route-details[hidden] { display: none; }
            .route-detail-grid {
                display: grid; grid-template-columns: repeat(auto-fit, minmax(8rem, 1fr)); gap: .7rem;
                margin: 0 0 .65rem;
            }
            .route-detail-grid dt { color: #c5bdba; font-size: .8rem; }
            .route-detail-grid dd { display: flex; align-items: center; margin: .15rem 0 0; font-weight: 700; }
            .route-detail-grid img { width: 22px; height: 22px; margin-inline-start: .3rem; object-fit: contain; }
            .route-details-note { color: #c5bdba; font-size: .82rem; line-height: 1.45; margin: 0 0 .7rem; }
            .route-details-note span { display: block; }
            .route-details-note span + span { margin-top: .2rem; }
            .route-follow:focus-visible { outline: 2px solid #e6ecf5; outline-offset: 2px; }
            .route-follow {
                background: #efb571; color: #25190f; border: 0; border-radius: .45rem;
                padding: .45rem .85rem; cursor: pointer; font: inherit; font-weight: 650;
            }
            .route-chevron {
                display: inline-grid; place-items: center; flex: 0 0 2.5rem;
                min-height: 2rem; color: #efb571; border: 1px solid transparent; border-radius: .45rem;
            }
            .route-option:hover .route-chevron { background: #30343e; }
            .route-option:focus-visible { outline: none; }
            .route-option:focus-visible .route-chevron { outline: 2px solid #a7b3c5; outline-offset: -2px; }
            .route-option[aria-expanded="true"] .route-chevron svg { transform: rotate(180deg); }
            .route-picker-title:empty { display: none; }
            .route-picker.is-following { margin: 0; }
            .route-picker.is-following .route-item { border: 0; background: transparent; }
            .route-picker.is-following .route-option {
                border: 0; box-shadow: none; border-radius: 0; background: transparent;
                padding: .6rem .85rem;
            }
            .route-picker.is-following .route-details {
                margin: 0; padding: .8rem 1rem; border: 0; border-top: 1px solid #45424a;
                border-radius: 0; background: transparent;
            }
            .route-picker.is-following .route-details-note { margin-bottom: .65rem; }
            @container (max-width: 40rem) {
                .route-option {
                    display: grid;
                    grid-template-columns: minmax(0, 1fr) 2.5rem;
                    grid-template-areas: "chain chevron" "metrics metrics" "risk risk";
                    gap: .3rem .5rem;
                }
                .route-chain { grid-area: chain; }
                .route-metrics { grid-area: metrics; margin-inline-start: 0; flex-wrap: wrap; }
                .route-risk { grid-area: risk; }
                .route-chevron { grid-area: chevron; }
            }
        """,
        js="""
            export default function({parentElement, data, setTriggerValue}) {
                const title = parentElement.querySelector('.route-picker-title');
                const list = parentElement.querySelector('.route-picker-list');
                title.textContent = data.title;
                parentElement.querySelector('.route-picker').classList.toggle('is-following', data.activeIndex != null);
                const sig = JSON.stringify(data);
                if (list.dataset.sig === sig) return;
                list.dataset.sig = sig;
                const root = list.getRootNode();
                const focused = root.activeElement;
                const previousRow = focused?.closest('.route-item');
                const focusedToken = previousRow?.dataset.routeToken;
                const focusedAction = focused?.classList.contains('route-follow');
                list.replaceChildren();
                const rows = [];
                const setOpen = (token) => {
                    list.dataset.open = token || '';
                    for (const row of rows) {
                        const opened = row.active ? data.activeOpen : row.token === token;
                        row.button.setAttribute('aria-expanded', String(opened));
                        row.panel.hidden = !opened;
                    }
                };
                for (const opt of data.options) {
                    const btn = document.createElement('button');
                    btn.type = 'button';
                    btn.className = 'route-option';
                    btn.setAttribute('aria-label', opt.ariaLabel);

                    const chain = document.createElement('span');
                    chain.className = 'route-chain';
                    const rank = document.createElement('span');
                    rank.className = 'route-rank';
                    rank.textContent = `#${opt.index + 1}`;
                    chain.append(rank);

                    opt.nodes.forEach((node, idx) => {
                        if (idx > 0) {
                            const arrow = document.createElement('span');
                            arrow.className = 'route-arrow';
                            arrow.textContent = '→';
                            chain.append(arrow);
                        }
                        if (node.icon) {
                            const img = document.createElement('img');
                            img.src = node.icon;
                            img.alt = node.name;
                            img.title = node.name;
                            img.onerror = () => {
                                const badge = document.createElement('span');
                                badge.className = 'route-badge';
                                badge.textContent = node.name;
                                img.replaceWith(badge);
                            };
                            chain.append(img);
                        } else {
                            const badge = document.createElement('span');
                            badge.className = 'route-badge';
                            badge.textContent = node.name;
                            chain.append(badge);
                        }
                    });

                    const metrics = document.createElement('span');
                    metrics.className = 'route-metrics';
                    const amount = (value, className, title) => {
                        const group = document.createElement('span');
                        group.className = `route-amount ${className}`;
                        group.title = title;
                        group.textContent = value;
                        if (data.baseIcon) {
                            const icon = document.createElement('img');
                            icon.src = data.baseIcon;
                            icon.alt = data.baseName;
                            icon.onerror = () => icon.replaceWith(document.createTextNode(data.baseName));
                            group.append(icon);
                        } else {
                            group.append(document.createTextNode(data.baseName));
                        }
                        return group;
                    };
                    const arrow = document.createElement('span');
                    arrow.className = 'route-arrow';
                    arrow.textContent = '→';
                    metrics.append(amount(opt.input, '', 'Начальная сумма'), arrow,
                                   amount(opt.output, 'route-profit', 'Итоговая сумма'));

                    const margin = document.createElement('span');
                    margin.className = 'route-margin';
                    margin.textContent = opt.margin;
                    metrics.append(margin);

                    const gold = document.createElement('span');
                    gold.className = 'route-gold';
                    const coin = document.createElement('img');
                    coin.src = data.goldIcon;
                    coin.alt = '';
                    gold.title = opt.goldTitle;
                    gold.append(coin, opt.gold);
                    metrics.append(gold);

                    const risk = document.createElement('span');
                    risk.className = 'route-risk';
                    risk.textContent = opt.risk;
                    risk.title = opt.riskDetail;
                    const chevron = document.createElement('span');
                    chevron.className = 'route-chevron';
                    chevron.setAttribute('aria-hidden', 'true');
                    chevron.innerHTML = '<svg viewBox="0 0 24 24" width="20" height="20" fill="currentColor"><path d="M7.41 8.59 12 13.17l4.59-4.58L18 10l-6 6-6-6z"/></svg>';
                    btn.append(chain, metrics, risk, chevron);

                    const panel = document.createElement('div');
                    panel.className = 'route-details';
                    panel.id = `route-details-${opt.index}`;
                    const active = opt.index === data.activeIndex;
                    btn.setAttribute('aria-controls', panel.id);
                    const grid = document.createElement('dl');
                    grid.className = 'route-detail-grid';
                    for (const [label, value, icon] of [
                        ['Вкладываешь', opt.input, data.baseIcon],
                        ['Расчётный итог', opt.output, data.baseIcon],
                        ['Прибыль', opt.profit, data.baseIcon],
                        ['Золото', opt.gold, data.goldIcon],
                    ]) {
                        const cell = document.createElement('div');
                        const term = document.createElement('dt');
                        term.textContent = label;
                        const definition = document.createElement('dd');
                        definition.textContent = value;
                        if (icon) {
                            const image = document.createElement('img');
                            image.src = icon;
                            image.alt = '';
                            definition.append(image);
                        }
                        cell.append(term, definition);
                        grid.append(cell);
                    }
                    const note = document.createElement('p');
                    note.className = 'route-details-note';
                    for (const text of opt.notes) {
                        const detail = document.createElement('span');
                        detail.textContent = text;
                        note.append(detail);
                    }
                    const follow = document.createElement('button');
                    follow.type = 'button';
                    follow.className = 'route-follow';
                    follow.textContent = active ? 'Завершить следование' : 'Следовать маршруту';
                    follow.onclick = () => setTriggerValue(active ? 'release' : 'follow', opt.token);
                    panel.append(grid);
                    if (note.textContent) panel.append(note);
                    if (active || !data.following) panel.append(follow);
                    rows.push({token: opt.token, button: btn, panel, active});
                    btn.onclick = () => {
                        if (active) setTriggerValue('toggleActive', true);
                        else setOpen(list.dataset.open === opt.token ? null : opt.token);
                    };
                    const card = document.createElement('div');
                    card.className = 'route-item';
                    card.dataset.routeToken = opt.token;
                    card.append(btn, panel);
                    list.append(card);
                }
                const currentOpen = rows.some(row => row.token === list.dataset.open) ? list.dataset.open : null;
                const initialOpen = data.initialOpen && rows.some(row => row.token === data.initialOpen) ? data.initialOpen : null;
                setOpen(currentOpen || initialOpen);
                if (focusedToken) {
                    const row = rows.find(entry => entry.token === focusedToken);
                    const action = focusedAction && !row?.panel.hidden ? row?.panel.querySelector('.route-follow') : null;
                    (action || row?.button)?.focus({preventScroll: true});
                }
            }
        """,
    )
    options = []
    for index, route in enumerate(routes):
        final, spent, steps = route
        profit = final - spent
        margin = profit / spent if spent else 0.0
        items = [steps[0][0].give, *(edge.get for edge, _, _ in steps)]
        risk, risk_detail, notes = _route_review(steps, names, gold_fees, gold_budget, history)
        options.append({
            "index": index + offset,
            "token": json.dumps([(edge.give, edge.get, edge.seen, paid, received)
                                 for edge, paid, received in steps], separators=(",", ":")),
            "profit": f"{profit:+,}".replace(",", " "),
            "risk": risk,
            "riskDetail": risk_detail,
            "notes": notes,
            "ariaLabel": f"{_route_label(index + offset, route, names, base_label)} · {risk} · Золото: {gold_labels[index]}",
            "gold": gold_labels[index],
            "goldTitle": ("Известная часть комиссии в золоте" if gold_labels[index].endswith("+")
                          else "Комиссия в золоте"),
            "nodes": [
                {"name": currency_name(item, names), "icon": currency_icon(item, icons)}
                for item in items
            ],
            "input": f"{spent:,}".replace(",", " "),
            "output": f"{final:,}".replace(",", " "),
            "margin": f"({margin:+.1%})",
        })
    def start_from_click():
        token = st.session_state.get(key, {}).get("follow")
        for option in options:
            if option["token"] == token:
                on_start(option["index"])
                break

    result = component(
        key=key,
        data={
            "title": "Варианты маршрутов" if show_title else "",
            "activeIndex": active_index,
            "activeOpen": active_open,
            "initialOpen": open_token,
            "following": following or active_index is not None,
            "baseName": base_label,
            "baseIcon": currency_icon(base, icons),
            "options": options,
            "goldIcon": gold_coin_url(),
        },
        on_follow_change=start_from_click if on_start else None,
        on_release_change=lambda: None,
        on_toggleActive_change=lambda: None,
    )
    if result.get("release"):
        return "release"
    if result.get("toggleActive"):
        return "toggle"
    # Older Streamlit versions may expose the event only in the component result.
    return next((option["index"] for option in options if option["token"] == result.get("follow")), None)


def ggg_flips(league, contact, auto):
    boundary = int(time.time()) // 3600 * 3600
    st.html(f"<style>.st-key-flip-gold-budget {{ --route-gold-coin: url('{gold_coin_url()}'); }}</style>")

    @st.fragment
    def refresh():
        with closing(connect()) as db:
            if st.session_state.get("ggg_flip_error"):
                st.warning("Не удалось обновить цены. Пока показываем последние сохранённые данные.")
            route_key = f"follow-route:{league}"
            cursor_key = f"follow-step:{league}"
            context_key = f"follow-options:{league}"
            follow_budget_key = f"follow-gold-budget:{league}"
            visibility_key = f"follow-open:{league}"
            open_token_key = f"flip-open-token:{league}"
            active = st.session_state.get(route_key)
            history_hours = ROUTE_CHECK_HOURS + 1
            market_key = (league, boundary, history_revision(db, league, boundary, history_hours))
            cached_market = st.session_state.get("flip_market_quotes")
            if cached_market is None or cached_market[0] != market_key:
                markets = db.execute(
                    """SELECT item, unit, seen, raw FROM stats
                       WHERE league=? AND source='GGG' AND seen>=? AND seen<?""",
                    (league, boundary - history_hours * 3600, boundary),
                ).fetchall()
                history = route_market_history(markets, boundary, ROUTE_CHECK_HOURS)
                market_items = {row[key] for row in markets if row["seen"] >= boundary - 7200
                                for key in ("item", "unit")}
                if not market_items:
                    market_items = {row[key] for row in markets for key in ("item", "unit")}
                cached_market = (market_key, history, market_items)
                st.session_state["flip_market_quotes"] = cached_market
            _, history, market_items = cached_market
            if not active and not market_items:
                st.info("Для этой лиги пока нет цен. Нажмите «Обновить» или дождитесь автоматической загрузки.")
                return
            names, icons = market_catalog()
            gold_fees = _gold_fee_catalog()["rates"]
            gold_budget = None
            if market_items:
                currencies = sorted(market_items, key=lambda item: (currency_name(item, names).casefold(), item))
                default = next((i for i, item in enumerate(currencies)
                                if item.rsplit("/", 1)[-1] == "CurrencyAddModToRare"), 0)
                with st.container(key="flip-filters", border=True):
                    budget_column, currency_column, gold_column = st.columns(3)
                    with budget_column:
                        capital = st.number_input("Стартовый капитал в валюте", min_value=1, value=100, step=1,
                                                  help="Подбор проверяет целые суммы в пределах ±15% от указанного капитала.",
                                                  key=f"flip_capital:{league}")
                    with currency_column:
                        base = pick_currency("Конечная валюта расчёта", [(item,) for item in currencies], default,
                                             key=f"base:{league}", names=names, icons=icons)[0]
                    with gold_column.container(key="flip-gold-budget"):
                        gold_budget = st.number_input(
                            "Максимальное количество золота",
                            min_value=0, value=None, step=1,
                            placeholder="Без лимита", key=f"flip_gold:{league}",
                            help="Учитываются только обмены, для которых известна комиссия.",
                        )
                    blacklist_pref_key = f"flip_blacklist:{league}"
                    try:
                        saved_blacklist = json.loads(preference(db, blacklist_pref_key, "[]") or "[]")
                    except (TypeError, ValueError):
                        saved_blacklist = []
                    if not isinstance(saved_blacklist, list):
                        saved_blacklist = []
                    blacklist_options = [item for item in currencies if item != base]
                    blacklist_default = [item for item in saved_blacklist if item in blacklist_options]
                    blacklist_widget_key = f"flip_blacklist_widget:{league}"
                    if blacklist_widget_key in st.session_state:
                        st.session_state[blacklist_widget_key] = [
                            item for item in st.session_state[blacklist_widget_key] if item in blacklist_options
                        ]
                    blacklist = st.multiselect(
                        "Исключённые сферы",
                        options=blacklist_options,
                        default=None if blacklist_widget_key in st.session_state else blacklist_default,
                        placeholder="Выберите валюты",
                        format_func=lambda item: currency_name(item, names),
                        key=blacklist_widget_key,
                    )
                    steps_column, sort_column = st.columns(2)
                    with steps_column:
                        max_steps = st.segmented_control(
                            "Максимальное количество шагов",
                            [2, 3, 4, 5],
                            default=5,
                            key=f"flip_max_steps:{league}",
                        ) or 5
                    with sort_column.container(key="flip-sort-control"):
                        sort_mode = st.segmented_control(
                            "Сортировка",
                            ["Оптимальный", "По прибыли", "По марже %", "На 10 000 золота"],
                            default="Оптимальный",
                            key=f"flip_sort:{league}",
                        ) or "Оптимальный"
                        by_margin = sort_mode == "По марже %"
                save_preference(db, blacklist_pref_key, json.dumps(blacklist))
                st.caption(
                    "Как рассчитан маршрут",
                    help=f"Маршрут возвращает вас в выбранную валюту за {max_steps} обменов или меньше. "
                         f"Начальная сумма может отличаться от указанной на 15% в обе стороны. "
                         f"На один обмен берём до {ROUTE_VOLUME_SHARE}% количества валюты, обменянной за прошлый час. "
                         "Прибыль считаем с запасом на случай, если курс станет хуже. "
                         "Риск выше, если прибыль небольшая, цены сильно менялись или данных мало. "
                         "Сортировка «Оптимальный» поднимает маршруты, которые дают прибыль и чаще "
                         "окупались за последние четыре часа. Сортировка «На 10 000 золота» поднимает "
                         "варианты, которые дают больше прибыли за то же золото. "
                         "Маршруты с неизвестной комиссией идут ниже.",
                )
            if market_items:
                excluded = frozenset(blacklist) - {base}
                route_query = (market_key, base, capital, max_steps, sort_mode, gold_budget, excluded)
                cached_routes = st.session_state.get("flip_ranked_routes")
                if cached_routes is None or cached_routes[0] != route_query:
                    edges = tuple(
                        edge for edge in history[boundary - 3600].values()
                        if edge.max_input and edge.give not in excluded and edge.get not in excluded
                    )
                    routes = best_ggg_routes(edges, base, capital, max_steps=max_steps, by_margin=by_margin,
                                             gold_budget=gold_budget, gold_fees=gold_fees,
                                             optimal=sort_mode == "Оптимальный",
                                             history=history if sort_mode == "Оптимальный" else None,
                                             by_gold=sort_mode == "На 10 000 золота")
                    st.session_state["flip_ranked_routes"] = (route_query, routes)
                else:
                    routes = cached_routes[1]
            if not active:
                if not routes:
                    filters = [f"Капитал: {capital:,}".replace(",", " "), f"до {max_steps} шагов"]
                    if gold_budget is not None:
                        filters.append(f"до {gold_budget:,} золота".replace(",", " "))
                    if excluded:
                        filters.append(f"исключено валют: {len(excluded)}")
                    st.info("С этими настройками прибыльных маршрутов не найдено.")
                    st.caption(" · ".join(filters))
                    return

                def start_route(selected_idx):
                    final, spent, steps = routes[selected_idx]
                    st.session_state[route_key] = (base, capital, final, spent, steps)
                    st.session_state[cursor_key] = 0
                    st.session_state[context_key] = (routes, selected_idx)
                    st.session_state[follow_budget_key] = gold_budget
                    st.session_state[visibility_key] = True
                    st.session_state.pop(open_token_key, None)

                st.html('<div class="flip-routes-heading">Варианты маршрутов</div>')
                selected_idx = pick_flip_route(
                    routes, names, icons, base, currency_name(base, names), gold_fees,
                    key=f"flip_route_details:{league}", show_title=False, history=history, gold_budget=gold_budget,
                    open_token=st.session_state.get(open_token_key), on_start=start_route,
                )
                if selected_idx is not None:
                    start_route(selected_idx)
                    st.rerun(scope="fragment")
                return
            active_base, _, final, spent, steps = active
            active_route = (final, spent, steps)
            saved_options, selected = st.session_state.get(context_key, ([active_route], 0))
            if market_items:
                active_path = tuple((edge.give, edge.get) for edge, _, _ in steps)
                alternatives = [
                    route for route in routes
                    if tuple((edge.give, edge.get) for edge, _, _ in route[2]) != active_path
                ]
                selected = min(selected, len(alternatives))
                options = [*alternatives[:selected], active_route, *alternatives[selected:]]
                alternative_base = base
            else:
                options = saved_options
                alternative_base = active_base
            opened = st.session_state.get(visibility_key, True)
            follow_budget = st.session_state.get(follow_budget_key)
            base_label = currency_name(alternative_base, names)
            st.html('<div class="flip-routes-heading">Варианты маршрутов</div>')
            if selected:
                pick_flip_route(
                    options[:selected], names, icons, alternative_base, base_label, gold_fees,
                    key=f"flip_previous_routes:{league}", show_title=False, following=True,
                    history=history, gold_budget=gold_budget,
                )
            with st.container(key="flip-follow-card", gap=None):
                st.html('<div class="flip-follow-tab">Следование</div>')
                with st.container(key="flip-follow-panel", border=True):
                    action = pick_flip_route(
                        [active_route], names, icons, active_base, currency_name(active_base, names), gold_fees,
                        key=f"flip_active_routes:{league}", offset=selected, active_index=selected,
                        active_open=opened, show_title=False, history=history, gold_budget=follow_budget,
                    )
                    if action == "release":
                        st.session_state[open_token_key] = json.dumps(
                            [(edge.give, edge.get, edge.seen, paid, received) for edge, paid, received in steps],
                            separators=(",", ":"),
                        )
                        for key in (route_key, cursor_key, context_key, visibility_key, follow_budget_key):
                            st.session_state.pop(key, None)
                        st.rerun(scope="fragment")
                    if action == "toggle":
                        st.session_state[visibility_key] = not opened
                        st.rerun(scope="fragment")
                    if opened:
                        with st.container(key="flip-follow-steps"):
                            render_steps(db, league, steps, boundary, names, icons, gold_fees, cursor_key, history, follow_budget)
            if options[selected + 1:]:
                pick_flip_route(
                    options[selected + 1:], names, icons, alternative_base, base_label, gold_fees,
                    key=f"flip_other_routes:{league}", offset=selected + 1, show_title=False, following=True,
                    history=history, gold_budget=gold_budget,
                )

    refresh()
    if auto:
        with closing(connect()) as db:
            revision = history_revision(db, league, boundary, PRICE_HISTORY_HOURS)
        poll_history(league, contact, boundary, PRICE_HISTORY_HOURS, revision)


def _complete_step(cursor_key, next_step):
    st.session_state[cursor_key] = next_step
    st.session_state[f"{cursor_key}:scroll"] = next_step


def render_steps(db, league, steps, boundary, names, icons, gold_fees, cursor_key, history, follow_budget):
    current = st.session_state.get(cursor_key, 0)
    scroll_to = st.session_state.pop(f"{cursor_key}:scroll", None)
    step_golds = step_gold_costs(steps, gold_fees)
    path = [edge for edge, _, _ in steps]
    profitable, checked = route_stability(path, steps[0][1], history, gold_budget=follow_budget, gold_fees=gold_fees)
    if checked:
        stability = f"Маршрут был бы прибыльным в {profitable} из {checked} часов, для которых есть цены."
    else:
        stability = "Пока мало данных, чтобы проверить, был ли маршрут прибыльным в прошлые часы."
    if missing := len(history) - checked:
        stability += f" Не хватило цен за {missing} ч."
    break_even_index, break_even_paid, break_even_needed = break_even_step(steps)
    with st.container(key="flip-follow-toolbar"):
        if current == len(steps):
            st.success("Маршрут завершён")
        else:
            st.markdown(f"**Текущий шаг {current + 1} из {len(steps)}**")
        if current < len(steps):
            fees = step_golds[current:]
            known = [cost for cost in fees if cost is not None]
            if known:
                total = f"{sum(known):,}".replace(",", " ")
                label = f"Осталось по плану {total} золота"
                if len(known) < len(fees):
                    label += " плюс неизвестные комиссии"
            else:
                label = "Комиссия оставшихся обменов неизвестна"
            st.caption(label)
        st.caption(stability)

    updated = {}
    blocked = None
    snapshot = boundary - 3600
    latest_rates = history[snapshot]
    if current < len(steps) and snapshot > max(edge.seen for edge, _, _ in steps) and latest_rates:
        remaining = [edge for edge, _, _ in steps[current:]]
        quotes, failure = replay_route(remaining, steps[current][1], latest_rates)
        updated = {current + index: quote for index, quote in enumerate(quotes)}
        if failure is None:
            final = quotes[-1][2]
            difference = final - steps[-1][2]
            currency = currency_name(steps[-1][0].get, names)
            final_text = f"{final:,}".replace(",", " ")
            change_text = f"{abs(difference):,}".replace(",", " ")
            if difference:
                direction = "больше" if difference > 0 else "меньше"
                comparison = f" Это на {change_text} {direction}, чем в исходном плане."
            else:
                comparison = " Столько же, сколько в исходном плане."
            st.info(f"По новым ценам в конце маршрута получится примерно {final_text} × {currency}.{comparison}")
        else:
            index = current + len(quotes)
            edge = steps[index][0]
            get = currency_name(edge.get, names)
            reason = {
                "missing": "Для этой пары валют пока нет новой цены",
                "volume": "За прошлый час обменяли слишком мало валюты для такой заявки",
                "zero": f"За эту сумму не получается купить даже 1 × {get}",
            }[failure]
            blocked = (index, f"По новым ценам выполнить этот шаг не получится. {reason}.")

    completed = st.expander(f"Выполненные обмены · {current}") if current else None
    histories = None
    for index, step in enumerate(steps):
        edge = step[0]
        with completed if index < current else nullcontext():
            with st.container(key=f"route-step-frame-{index}"):
                show_exchange_card(index, step, names, icons, current, gold_cost=step_golds[index],
                                   scroll_to=index == scroll_to)
                if blocked and index == blocked[0]:
                    st.warning(blocked[1])
                if index == break_even_index:
                    give = currency_name(edge.give, names)
                    get = currency_name(edge.get, names)
                    st.caption(
                        f"Чтобы не уйти в минус, за {break_even_paid:,} × {give} "
                        f"нужно получить хотя бы {break_even_needed:,} × {get}.".replace(",", " ")
                    )
                if index in updated:
                    new_edge, new_paid, new_received = updated[index]
                    if (new_edge.rate, new_paid, new_received) != (edge.rate, step[1], step[2]):
                        give = currency_name(edge.give, names)
                        get = currency_name(edge.get, names)
                        st.caption(f"По новым ценам · {new_paid:,} × {give} → {new_received:,} × {get}".replace(",", " "))
                chart_key = f"flip-step-chart:{league}:{index}:{edge.give}:{edge.get}"
                expanded = st.session_state.get(chart_key, False)
                with st.container(horizontal=True, vertical_alignment="center",
                                  horizontal_alignment="distribute" if current == index else "right"):
                    if current == index:
                        st.button("Обмен выполнен", key=f"complete-step-{index}", type="primary",
                                  on_click=_complete_step, args=(cursor_key, index + 1))
                    st.button(
                        "Скрыть графики" if expanded else "Графики",
                        key=f"market-chart-arrow-{chart_key}", type="secondary",
                        icon=":material/show_chart:",
                        help=f"{'Свернуть' if expanded else 'Раскрыть'} графики шага {index + 1}",
                        on_click=st.session_state.__setitem__, args=(chart_key, not expanded),
                    )
                if expanded:
                    if histories is None:
                        items = list(dict.fromkeys(item for leg, _, _ in steps for item in (leg.give, leg.get)))
                        histories = route_price_history(db, league, items, boundary)
                    for column, item in zip(st.columns(2), (edge.give, edge.get)):
                        with column:
                            unit = "Сферы возвышения" if item == DIVINE_ORB else "Божественные сферы"
                            show_hourly_chart(currency_name(item, names), unit, histories[item],
                                              boundary, hours=PRICE_HISTORY_HOURS, height=205, polished=True)
