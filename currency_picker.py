import json

import streamlit as st

from ggg_flips import currency_icon, currency_name


def pick_currency(label, choices, default=0, *, key, names=None, icons=None):
    def picker_label(items):
        return " / ".join(currency_name(item, names) for item in items)

    if not hasattr(st.components, "v2"):
        return st.selectbox(label, choices, index=default, format_func=picker_label, key=key)

    options = {
        json.dumps(items, ensure_ascii=False): items
        for items in choices
    }
    default_key = next(value for value, items in options.items() if items == choices[default])
    component = st.components.v2.component(
        "market_currency_picker",
        html='<label class="picker-label"></label><details><summary></summary>'
             '<div class="picker-panel"><input type="search"><div class="picker-options"></div></div></details>',
        css="""
            .picker-label { display: block; margin-bottom: .35rem; font-size: .875rem; }
            details { color: var(--st-text-color); }
            summary, .picker-panel {
                background: var(--st-secondary-background-color);
                border: 1px solid rgba(128, 128, 128, .35);
                border-radius: .5rem;
                padding: .4rem .6rem;
            }
            summary { cursor: pointer; list-style: none; display: flex; align-items: center; gap: .45rem; }
            summary {
                box-sizing: border-box; min-height: var(--control-height, 2.5rem);
                padding-block: .2rem;
            }
            summary span { min-width: 0; overflow-wrap: anywhere; }
            @media (prefers-reduced-motion: no-preference) {
                details[open] .picker-panel { animation: reveal-options 140ms ease-out; }
                summary::after { transition: transform 140ms ease; }
                details[open] summary::after { transform: rotate(180deg); }
            }
            @keyframes reveal-options {
                from { opacity: .55; transform: translateY(-3px); }
                to { opacity: 1; transform: translateY(0); }
            }
            summary::-webkit-details-marker { display: none; }
            summary::after { content: '▾'; margin-inline-start: auto; }
            .picker-panel { margin-top: .3rem; }
            .picker-panel input {
                box-sizing: border-box; width: 100%; min-height: var(--control-height, 2.5rem); padding: .35rem .6rem;
                color: inherit; background: var(--st-background-color);
                border: 1px solid rgba(128, 128, 128, .45); border-radius: .35rem;
            }
            .picker-options { max-height: 16rem; overflow: auto; margin-top: .35rem; }
            button {
                display: flex; width: 100%; align-items: center; gap: .45rem;
                padding: .3rem .4rem; border: 0; border-radius: .3rem; background: transparent;
                color: inherit; text-align: left; cursor: pointer; font: inherit;
            }
            button:hover, button:focus-visible, button[aria-pressed=true] {
                background: var(--st-background-color);
            }
            img { width: 1.65rem; height: 1.65rem; object-fit: contain; flex-shrink: 0; }
        """,
        js="""
            export default function ({parentElement, data, setStateValue}) {
                const details = parentElement.querySelector('details');
                const title = parentElement.querySelector('.picker-label');
                const summary = details.querySelector('summary');
                const search = details.querySelector('input');
                const list = details.querySelector('.picker-options');
                const selected = data.options.find(option => option.id === data.selected);
                title.textContent = data.label;
                search.setAttribute('aria-label', data.searchLabel);
                search.placeholder = data.searchLabel;

                function parts(element, option) {
                    element.replaceChildren();
                    for (const src of option.icons) {
                        if (!src) continue;
                        const icon = document.createElement('img');
                        icon.alt = '';
                        icon.loading = 'lazy';
                        icon.onerror = () => icon.remove();
                        icon.src = src;
                        element.append(icon);
                    }
                    const name = document.createElement('span');
                    name.textContent = option.label;
                    element.append(name);
                }

                function render() {
                    const query = search.value.trim().toLocaleLowerCase();
                    const matches = data.options.filter(option =>
                        option.label.toLocaleLowerCase().includes(query)
                    ).slice(0, 100);
                    const buttons = matches.map(option => {
                        const button = document.createElement('button');
                        button.type = 'button';
                        button.setAttribute('aria-pressed', String(option.id === data.selected));
                        parts(button, option);
                        button.onclick = () => {
                            details.open = false;
                            parts(summary, option);
                            summary.focus();
                            setStateValue('value', option.id);
                        };
                        return button;
                    });
                    list.replaceChildren(...buttons);
                }

                const signature = JSON.stringify(data);
                if (details.pickerSignature === signature) return;
                details.pickerSignature = signature;
                if (selected) parts(summary, selected);
                search.oninput = render;
                details.ontoggle = () => {
                    if (details.open) {
                        search.value = '';
                        render();
                        search.focus();
                    }
                };
                details.onkeydown = event => {
                    if (event.key === 'Escape' && details.open) {
                        details.open = false;
                        summary.focus();
                    }
                };
                if (details.open) render();
            }
        """,
    )
    state = st.session_state.get(key, {})
    selected = state.get("value", default_key)
    if selected not in options:
        selected = default_key
    result = component(
        key=key,
        data={
            "label": label,
            "searchLabel": "Поиск по названию",
            "selected": selected,
            "options": [
                {"id": value, "label": picker_label(items), "icons": [currency_icon(item, icons) for item in items]}
                for value, items in options.items()
            ],
        },
        default={"value": selected},
        on_value_change=lambda: None,
    )
    return options.get(result.value, options[selected])
