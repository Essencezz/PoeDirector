import json
import re
from contextlib import closing
from inspect import signature
import streamlit as st
from sources import fetch
from storage import connect
from trade_search import (
    ITEM_CATEGORIES,
    KNOWN_TRADE_BASES,
    catalog_stat_ids,
    parse_trade_stats,
    rare_trade_url,
    resolve_trade_base,
    stat_key,
    stat_suggestions,
    trade_base_options,
    trade_stat_id,
)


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
                height: var(--control-height, 2.5rem);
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
    if "on_change" in signature(st.expander).parameters:
        panel = st.expander("Составить поиск предмета", key="market_trade_search", on_change="rerun")
        if panel.open:
            st.session_state["market_trade_loaded"] = True
        elif not st.session_state.get("market_trade_loaded"):
            return
    else:
        panel = st.expander("Составить поиск предмета")
    with panel:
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
