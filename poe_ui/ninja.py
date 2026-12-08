from math import floor

import streamlit as st

from ninja_builds import CLASSES, league_slug, parse_build, ranked_builds, save_build


def build_thresholds(builds, league, selected):
    top = builds[:5]
    suggested = (
        floor(min(build.dps for build in top)),
        floor(min(build.ehp for build in top)),
    ) if top else (0, 0)
    scope = f"craft-ninja-filters-{league}-{selected}"
    labels = ("Минимальный DPS", "Минимальное эффективное здоровье")
    keys = (f"{scope}-dps", f"{scope}-ehp")
    overrides = st.session_state.setdefault("craft-ninja-threshold-overrides", {})

    def remember(key):
        overrides[key] = st.session_state[key]

    if top:
        st.caption(f"Рекомендация по лучшим импортированным билдам этого класса и лиги · {len(top)} в выборке.")
    else:
        st.caption("Пороги появятся после импорта билда с DPS и эффективным здоровьем.")
    if any(key in overrides for key in keys) and st.button("Вернуть рекомендованные пороги", key=f"{scope}-reset"):
        for key in keys:
            overrides.pop(key, None)

    values = []
    for column, key, label, default in zip(st.columns(2), keys, labels, suggested):
        st.session_state[key] = overrides.get(key, default)
        values.append(column.number_input(label, min_value=0, step=1, key=key,
                                          on_change=remember, args=(key,)))
    return tuple(values)


def show_ninja_builds(db, league):
    st.markdown("#### Эталонные билды poe.ninja")
    selected = st.session_state.get("craft-ninja-class", "Warrior")
    classes = list(CLASSES.items())
    for start in range(0, len(classes), 5):
        for column, (key, (label, icon)) in zip(st.columns(5), classes[start:start + 5]):
            if column.button(label, icon=f":material/{icon}:", type="primary" if key == selected else "secondary",
                             key=f"craft-ninja-class-{key}", use_container_width=True):
                st.session_state["craft-ninja-class"] = key
                st.rerun()
    label = CLASSES[selected][0]
    with st.expander(f"Добавить билд · {label}"):
        st.link_button("Открыть персонажей на poe.ninja", f"https://poe.ninja/poe2/builds/{league_slug(league)}")
        st.caption("Скопируй ссылку и код PoB из профиля персонажа 95+. Если в коде нет DPS или EHP, укажи их с профиля.")
        with st.form(f"craft-ninja-import-{league}-{selected}"):
            profile = st.text_input("Ссылка на персонажа")
            export = st.text_area("Код Path of Building")
            damage, defence = st.columns(2)
            dps = damage.number_input("DPS с профиля · необязательно", min_value=0, value=0, step=1000)
            ehp = defence.number_input("EHP с профиля · необязательно", min_value=0, value=0, step=1000)
            submitted = st.form_submit_button("Добавить билд")
        if submitted:
            try:
                build = parse_build(profile, export, league, selected, dps, ehp)
                save_build(db, league, build)
            except ValueError as exc:
                st.warning(str(exc))
            else:
                st.success(f"Добавлен билд {build.name}.")
    ranked, missing_stats = ranked_builds(db, league, selected)
    with st.expander("Фильтры урона и выживаемости"):
        min_dps, min_ehp = build_thresholds(ranked, league, selected)
    builds = [build for build in ranked if build.dps >= min_dps and build.ehp >= min_ehp]
    if builds:
        st.caption(f"{label} · {league} · уровень 95+. Порядок учитывает DPS и эффективное здоровье.")
        st.dataframe(
            [{"Персонаж": build.name, "Подкласс": build.ascendancy, "Уровень": build.level,
              "DPS": build.dps, "Эффективное здоровье": build.ehp, "Профиль": build.url}
             for build in builds],
            hide_index=True,
            column_config={"Профиль": st.column_config.LinkColumn(display_text="Открыть")},
        )
    else:
        st.info(f"Для класса «{label}» пока нет импортированных билдов, подходящих под фильтры.")
    if missing_stats:
        st.caption(f"Без DPS или эффективного здоровья в экспорте: {missing_stats}. Такие билды вне рейтинга.")
    return builds
