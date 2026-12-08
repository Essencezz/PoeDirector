import json
from hashlib import sha256
import streamlit as st
from craft_simulator import (
    ATLAS_CLASSES,
    CraftState,
    MAGIC_ONLY,
    RARITY_LABELS,
    apply_outcome,
    available_actions,
    load_pool_classes,
    load_pools,
    mod_id,
    mod_key,
    mod_label,
    mod_matches,
    parse_item,
    pool_options,
    roll_pool,
    top_tier_chance,
)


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


def show_craft_calculator(db):
    with st.form("craft_calculator"):
        clipboard = st.text_area("Текст предмета из игры", height=155,
                                 placeholder="В игре наведи курсор на предмет, нажми Ctrl+C и вставь текст сюда.")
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
        parsed_lines = list(item.affixes)
        while parsed_lines:
            line = parsed_lines.pop(0)
            combined = mod_matches(f"{line}, {parsed_lines[0]}", pool, translations) if parsed_lines else []
            if len(combined) == 1:
                options = combined
                parsed_lines.pop(0)
            else:
                options = mod_matches(line, pool, translations)
            if len(options) == 1:
                found.append(options[0])
            else:
                choice = st.selectbox(
                    f"Уточни свойство «{line}»", options or list(mods), index=None,
                    format_func=lambda key: f"{sides[mods[key]['type']]} · {labels[key]}",
                    key=f"craft-match-{item_key}-{len(item.affixes) - len(parsed_lines)}",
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
    weighted = all(weight is not None for _, _, outcomes in actions for _, _, weight in outcomes)
    if weighted:
        priorities = set(st.multiselect(
            "Приоритетные свойства",
            [key for key, mod in mods.items() if any(tier["tier"] == 1 for tier in mod["tiers"])],
            format_func=lambda key: f"{labels[key]} · {sides[mods[key]['type']]}",
            key=f"craft-priorities-{item_key}",
            help="Выбери полезные для твоего билда свойства. Если список пуст, сравниваются все доступные T1.",
        ))
        ranked = [(action, top_tier_chance(action[2], priorities)) for action in actions]
        ranked.sort(key=lambda entry: entry[1], reverse=True)
        best, best_chance = ranked[0]
        if best_chance:
            st.success(f"Рекомендуемый вариант — {best[0]}. Шанс получить подходящее T1 за один бросок: {best_chance:.2%}.")
        else:
            st.info("Для текущего предмета подходящих исходов T1 на этом шаге нет.")
        goal_key = sha256(repr(sorted(priorities)).encode()).hexdigest()[:8]
    else:
        ranked = [(action, None) for action in actions]
        goal_key = "eligibility"
        st.info("Для этой базы известны возможные исходы. Подтверждённых весов для процентов и рейтинга валют пока нет.")
    (currency, rarity, outcomes), _ = st.selectbox(
        "Валюта для следующего шага", ranked,
        format_func=lambda entry: f"{entry[0][0]} · T1 {entry[1]:.2%}" if entry[1] is not None else entry[0][0],
        key=f"craft-action-{step_key}-{goal_key}",
    )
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
