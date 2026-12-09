import json
from contextlib import closing
from functools import lru_cache
from hashlib import sha256

import streamlit as st

from storage import connect

from craft_simulator import (ATLAS_CLASSES, CraftState, MAGIC_ONLY, RARITY_LABELS, apply_outcome, available_actions,
                             grouped_mod_matches, load_pool_classes, load_pools, mod_id, mod_key, mod_label,
                             parse_item, pool_options, roll_pool)
from craft_value import (CURRENCY_IDS, OMEN_IDS, action_cost, ggg_prices_in_exalted, reachable_targets,
                         recommend_action, step_value, target_chances)
from ninja_builds import CLASSES as NINJA_CLASSES, comparable_equipment

from .ninja import show_ninja_builds


@lru_cache(maxsize=2)
def explicit_trade_stats(body):
    groups = json.loads(body)["result"] if body else ()
    return {entry["id"]: entry["text"] for group in groups for entry in group["entries"]
            if entry["type"] == "explicit"}


def craft_translations(db):
    texts = []
    for host in ("www.pathofexile.com", "ru.pathofexile.com"):
        row = db.execute("SELECT body FROM cache WHERE url = ?",
                         (f"https://{host}/api/trade2/data/stats",)).fetchone()
        try:
            texts.append(explicit_trade_stats(row[0] if row else None))
        except (ValueError, KeyError, TypeError):
            return {}
    english, russian = texts
    return {mod_key(label): russian[stat_id] for stat_id, label in english.items() if stat_id in russian}


def show_craft_value(item, pool, translations, labels, state, actions, step_key, guide_set,
                     action_costs=None, selected_action_name=None):
    with st.expander("Стоит ли докрафчивать?", expanded=True):
        tier_mode = st.checkbox("Успех — только T1", value=True, key=f"craft-value-tier-{step_key}")
        references = {}
        for build in guide_set:
            for slot, affixes in comparable_equipment(build, item):
                targets = {options[0] for _, options in grouped_mod_matches(affixes, pool, translations)
                           if len(options) == 1}
                if targets:
                    references[(build.url, slot)] = (build, targets)
        if not references:
            st.info("Добавь билд выбранного класса с подходящей экипировкой, чтобы рассчитать шансы по его свойствам.")
            return None
        choice = st.selectbox(
            "Эталон эндгейм-билда", [None, *references],
            format_func=lambda key: (
                f"{references[key][0].name} · {key[1]}" if key else "Подобрать автоматически"
            ),
            key=f"craft-reference-{step_key}",
        )
        if choice is None:
            current = set(state.mods)
            choice = max(references, key=lambda key: len(current & references[key][1]))
        build, targets = references[choice]
        st.link_button(build.name, build.url)
        present = targets.intersection(state.mods)
        missing = targets - present
        st.caption("Совпадают группы · " + ("; ".join(sorted({labels[key] for key in present})) or "—"))
        if not missing:
            st.info("Все распознанные целевые группы уже есть. Этот бросок может добавить другие свойства.")
            return None, 0, missing, tier_mode
        recommended_action, recommended_chance = recommend_action(actions, missing, tier_mode)
        active_action = next(
            (entry for entry in actions if entry[0] == selected_action_name),
            recommended_action,
        )
        chance = target_chances(active_action[2], missing)[int(tier_mode)]
        reachable = reachable_targets(active_action[2], missing, tier_mode)
        if reachable:
            st.caption("Цели этого шага · " + "; ".join(sorted({labels[key].replace("#% ", "").replace("# ", "") for key in reachable})))
        if chance is None:
            st.info("Для выбора лучшего способа и расчёта окупаемости нужны веса исходов этой базы.")
            return active_action, None, missing, tier_mode
        if not recommended_chance:
            st.warning("Ни один из рассчитанных способов не даёт целевого свойства на этом шаге.")
            return active_action, 0, missing, tier_mode
        currency = active_action[0]
        if currency == recommended_action[0]:
            st.success(f"{currency} · шанс на цель {chance:.2%}")
        else:
            st.info(f"{currency} · шанс на цель {chance:.2%} (лучший: {recommended_action[0]} · {recommended_chance:.2%})")
        st.caption("Укажи цены сопоставимых лотов в Сферах возвышения.")
        current_col, cost_col = st.columns(2)
        hit_col, miss_col = st.columns(2)
        current = current_col.number_input("Цена предмета сейчас", min_value=0.0, value=None, key=f"craft-value-current-{step_key}")
        estimated_cost = (action_costs or {}).get(currency)
        default_cost = round(estimated_cost, 2) if estimated_cost is not None else None
        cost = cost_col.number_input("Стоимость шага с оменом, если нужен", min_value=0.0, value=default_cost,
                                     key=f"craft-value-cost-{step_key}-{currency}")
        if estimated_cost is not None:
            cost_col.caption(f"Цена GGG: {estimated_cost:.2f} Возв.")
        hit = hit_col.number_input("Цена после успеха", min_value=0.0, value=None,
                                   key=f"craft-value-hit-{step_key}")
        miss = miss_col.number_input("Цена после промаха", min_value=0.0, value=None,
                                     key=f"craft-value-miss-{step_key}")
        if any(value is None for value in (current, cost, hit, miss)):
            st.link_button("Посмотреть цены на PoE 2 Trade", "https://ru.pathofexile.com/trade2")
            return active_action, chance, missing, tier_mode
        gain = step_value(chance, current, hit, miss, cost)
        if gain > 0.000001:
            st.success(f"Докрафчивать · ожидаемый выигрыш {gain:+.2f} Сферы возвышения.")
        else:
            st.warning(f"Остановиться · ожидаемое изменение {gain:+.2f} Сферы возвышения.")
        st.caption(f"Шанс успеха {chance:.2%}. Оценка сравнивает один бросок с продажей предмета сейчас "
                   "и опирается на введённые цены.")
        return active_action, chance, missing, tier_mode


def show_craft_calculator(db, league):
    @st.fragment
    def render_craft():
        with closing(connect()) as frag_db:
            _render_craft_calculator(frag_db, league)

    render_craft()


def _render_craft_calculator(db, league):
    with st.form("craft_calculator"):
        clipboard = st.text_area("Текст предмета из игры", height=155,
                                 placeholder="В игре наведи курсор на предмет, нажми Ctrl+C и вставь текст сюда.")
        if st.form_submit_button("Разобрать предмет", type="primary"):
            st.session_state["craft_clipboard"] = clipboard
            st.session_state.pop("craft_preview", None)
    selected_class = st.session_state.get("craft-ninja-class", "Warrior")
    class_label = NINJA_CLASSES.get(selected_class, (selected_class,))[0]
    with st.expander(f"Эталонные билды poe.ninja · {class_label}", expanded=False):
        guide_set = show_ninja_builds(db, league)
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
                st.rerun(scope="fragment")

    actions = [(name, rarity, roll_pool(pool, state, rarity, floor, side))
               for name, rarity, floor, side in available_actions(state)]
    actions = [(name, rarity, outcomes) for name, rarity, outcomes in actions if outcomes]
    if not actions:
        st.info("Для добавления нового свойства нет доступных исходов.")
        return
    selected_class = st.session_state.get("craft-ninja-class", "Warrior")
    step_key = f"{item_key}-{len(history)}-{league}-{selected_class}"
    prices = ggg_prices_in_exalted(db, league, (*CURRENCY_IDS.values(), *OMEN_IDS.values()))
    action_costs = {name: action_cost(name, prices) for name, _, _ in actions}
    chosen_name = st.session_state.get(f"craft-action-{step_key}")
    if isinstance(chosen_name, tuple):
        chosen_name = chosen_name[0]
    recommendation = show_craft_value(
        item, pool, translations, labels, state, actions, step_key, guide_set,
        action_costs=action_costs, selected_action_name=chosen_name,
    )
    if recommendation is None or recommendation[0] is None:
        targets = mods.keys()
        t1_only = True
        has_targets = False
        action, chance = recommend_action(actions, targets, t1_only=True)
        if recommendation is None:
            if chance:
                st.success(f"{action[0]} · шанс на любой T1 {chance:.2%}")
            elif chance is not None:
                st.info("На этом шаге ни один из рассчитанных способов не даёт T1.")
    else:
        action, chance, targets, t1_only = recommendation
        has_targets = True

    chance_col = "Шанс на цель" if has_targets else "Шанс на T1"
    has_prices = any(action_costs.get(name) is not None for name, _, _ in actions)
    comparison_rows = []
    for name, _, action_outcomes in actions:
        entry_chance = target_chances(action_outcomes, targets)[int(t1_only)]
        row = {
            "Способ": name,
            chance_col: 100 * entry_chance if entry_chance is not None else None,
            "Целей": len(reachable_targets(action_outcomes, targets, t1_only)),
        }
        if has_prices:
            price = action_costs.get(name)
            row["Цена (Возв.)"] = round(price, 2) if price is not None else None
        comparison_rows.append(row)
    column_config = {chance_col: st.column_config.NumberColumn(format="%.2f %%")}
    if has_prices:
        column_config["Цена (Возв.)"] = st.column_config.NumberColumn(format="%.2f")
    st.dataframe(comparison_rows, column_config=column_config, hide_index=True)

    default_index = next((index for index, entry in enumerate(actions) if entry[0] == action[0]), 0)
    selected_action = st.selectbox(
        "Способ крафта",
        actions,
        index=default_index,
        format_func=lambda entry: entry[0],
        key=f"craft-action-{step_key}",
    )
    currency, rarity, outcomes = selected_action
    selected_chance = target_chances(outcomes, targets)[int(t1_only)]
    weighted = selected_chance is not None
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
        st.rerun(scope="fragment")
    st.caption((
        "Шансы приблизительные: вес исхода делится на общий вес доступных исходов. "
        "Снимок весов от 07.12.2026. " if weighted else
        "[Каталог исходов ExileDB](https://exiledb.com/mods) · [Реликвии PoE2DB](https://poe2db.tw/us/Relics). "
    ) +
        "Предпросмотр применяет выбранный результат только к копии. "
        "[Craft of Exile](https://beta.craftofexile.com/?game=poe2) · "
        "[Данные весов, CC BY-NC-SA 4.0](https://github.com/solven-eu/craft_simulator/blob/master/docs/sources.md)"
    )
