from html import escape
import streamlit as st
from ggg_flips import currency_icon, currency_name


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


def show_route(title, steps, note=""):
    st.subheader(title)
    for index, (give, get) in enumerate(steps, 1):
        st.markdown(f'<div class="scanner-step"><span class="scanner-step-number">{index}</span>'
                    f'{escape(give)} → {escape(get)}</div>', unsafe_allow_html=True)
    st.caption(note)


def copy_currency_button(item, amount, names, icons, direction):
    label = currency_name(item, names)
    return (f'<button type="button" class="copy-currency" data-name="{escape(label, quote=True)}" '
            f'aria-label="{direction} {amount} · Скопировать {escape(label, quote=True)}" '
            f'title="Скопировать: {escape(label, quote=True)}"><small>{direction}</small>'
            f'{currency_chip(label, item, icons, amount=str(amount))}</button>')


def show_exchange_card(index, step, names, icons, current):
    edge, paid, received = step
    give = copy_currency_button(edge.give, paid, names, icons, "Отдаёшь")
    get = copy_currency_button(edge.get, received, names, icons, "Получаешь")
    card = st.components.v2.component(
        "exchange_card", html='<div class="exchange-card"></div>',
        isolate_styles=False,
        js="""
        export default function({parentElement, data}) {
            const root = parentElement.querySelector('.exchange-card');
            if (root.dataset.content !== data) {
                const focused = root.contains(document.activeElement) ? document.activeElement.dataset.name : null;
                root.innerHTML = data;
                root.dataset.content = data;
                if (focused) {
                    [...root.querySelectorAll('button')].find(button => button.dataset.name === focused)
                        ?.focus({preventScroll: true});
                }
            }
            root.onclick = async event => {
                const button = event.target.closest('button[data-name]');
                if (!button) return;
                const status = root.querySelector('[role=status]');
                try {
                    await navigator.clipboard.writeText(button.dataset.name);
                } catch {
                    const range = document.createRange();
                    range.selectNodeContents(button.querySelector('.scanner-step-currency-name'));
                    const selection = window.getSelection();
                    selection.removeAllRanges();
                    selection.addRange(range);
                    if (!document.execCommand('copy')) {
                        status.textContent = 'Скопируйте выделенное название через Ctrl+C';
                        return;
                    }
                    selection.removeAllRanges();
                }
                status.textContent = '✓ Скопировано';
                setTimeout(() => { status.textContent = ''; }, 1200);
            };
        }
        """,
    )
    mark = ' active-step' if current == index else ''
    number = '✓' if current is not None and index < current else str(index + 1)
    card(data=f'<div class="scanner-step{mark}"><span class="scanner-step-number">{number}</span>'
              f'<div class="scanner-step-exchange">{give}<span class="scanner-step-arrow">→</span>{get}</div>'
              '</div><small role="status"></small>', key=f"exchange-{index}")
