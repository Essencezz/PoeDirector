import json
from datetime import datetime
from hashlib import sha256
from urllib.parse import urlencode

import streamlit as st

from craft_simulator import (ATLAS_CLASSES, CraftState, MAGIC_ONLY, RARITY_LABELS, apply_outcome, available_actions,
                             grouped_mod_matches, load_pool_classes, load_pools, mod_id, mod_key, mod_label,
                             parse_item, pool_options, roll_pool)
from craft_value import build_targets, matching_references, reachable_targets, recommend_action, step_value
from craft_guides import (PATCH, GuideAccessDenied, add_guide_by_url, add_guide_from_text,
                          patch_for_league, refresh_guides, saved_guides, search_guides)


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
