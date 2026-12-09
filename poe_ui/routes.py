import base64
from functools import lru_cache
from html import escape
from pathlib import Path
import streamlit as st
from ggg_flips import currency_icon, currency_name


@lru_cache(maxsize=1)
def gold_coin_url():
    path = Path(__file__).resolve().parents[1] / "gold-coin.webp"
    return "data:image/webp;base64," + base64.b64encode(path.read_bytes()).decode("ascii")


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


def copy_currency_button(item, amount, names, icons, direction):
    label = currency_name(item, names)
    quantity = f"{amount:,}".replace(",", " ")
    return (f'<button type="button" class="copy-currency" data-name="{escape(label, quote=True)}" '
            f'aria-label="{direction} {amount} · Скопировать {escape(label, quote=True)}" '
            f'title="Скопировать: {escape(label, quote=True)}"><small>{direction}</small>'
            f'{currency_chip(label, item, icons, amount=quantity)}</button>')


def show_exchange_card(index, step, names, icons, current, gold_cost=None, *, scroll_to=False):
    edge, paid, received = step
    give = copy_currency_button(edge.give, paid, names, icons, "Отдаёшь")
    get = copy_currency_button(edge.get, received, names, icons, "Получаешь")
    coin = f'<img src="{gold_coin_url()}" alt="" width="18" height="18">'
    if gold_cost is not None:
        gold_text = f"{gold_cost:,}".replace(",", " ")
        gold_html = f'<div class="scanner-step-gold">{coin} Золото за обмен: <strong>{gold_text}</strong></div>'
    else:
        gold_html = f'<div class="scanner-step-gold">{coin} Золото за обмен: <span class="scanner-step-gold-missing">нет ставки</span></div>'
    card = st.components.v2.component(
        "exchange_card", html='<div class="exchange-card"></div>',
        isolate_styles=False,
        js="""
        export default function({parentElement, data}) {
            const root = parentElement.querySelector('.exchange-card');
            if (root.dataset.content !== data.content) {
                const focused = root.contains(document.activeElement) ? document.activeElement.dataset.name : null;
                root.innerHTML = data.content;
                root.dataset.content = data.content;
                if (focused) {
                    [...root.querySelectorAll('button')].find(button => button.dataset.name === focused)
                        ?.focus({preventScroll: true});
                }
            }
            if (data.scrollTo && !root.dataset.scrolled) {
                root.dataset.scrolled = 'true';
                requestAnimationFrame(() => root.scrollIntoView({block:'center'}));
            } else if (!data.scrollTo) {
                delete root.dataset.scrolled;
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
                status.textContent = `Скопировано: ${button.dataset.name}`;
                clearTimeout(status.hideTimer);
                status.hideTimer = setTimeout(() => { status.textContent = ''; }, 1600);
            };
        }
        """,
    )
    mark = ' active-step' if current == index else ''
    number = '✓' if current is not None and index < current else str(index + 1)
    content = (f'<div class="scanner-step{mark}"><span class="scanner-step-number">{number}</span>'
              f'<div class="scanner-step-body"><div class="scanner-step-exchange">{give}<span class="scanner-step-arrow">→</span>{get}</div>'
              f'{gold_html}</div></div><small role="status"></small>')
    card(data={"content": content, "scrollTo": scroll_to}, key=f"exchange-{index}")
