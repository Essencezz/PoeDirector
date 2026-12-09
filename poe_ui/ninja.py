from math import ceil, floor
from statistics import fmean

import streamlit as st

from ninja_builds import (CLASSES, MIN_BUILD_LEVEL, build_search_url, parse_build, rank_builds, ranked_builds,
                          reference_builds, save_build)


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
        st.caption(f"Рекомендация по лучшим билдам этого класса и лиги · {len(top)} в выборке.")
    else:
        st.caption("Рекомендованные пороги появятся, когда будут доступны билды с DPS и эффективным здоровьем.")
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
                st.rerun(scope="fragment")
    label = CLASSES[selected][0]
    st.caption(f"{label} · {league} · уровень {MIN_BUILD_LEVEL}+")
    try:
        reviewed_on, references = reference_builds(league, selected)
    except ValueError as exc:
        st.warning(str(exc))
        reviewed_on, references = None, []
    if references:
        st.caption(f"Готовая подборка проверена {reviewed_on:%d.%m.%Y}.")

    with st.expander("Добавить билд в подборку"):
        search = st.container()
        st.caption(f"Скопируй ссылку и код PoB из профиля персонажа {MIN_BUILD_LEVEL}+. "
                   "Если в коде нет DPS или EHP, укажи их с профиля.")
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
                st.success(f"Билд {build.name} сохранён на этом компьютере.")
        local_builds, missing_stats = ranked_builds(db, league, selected)
        if missing_stats:
            st.caption(f"Добавленные билды без DPS или эффективного здоровья пока вне рейтинга · {missing_stats}.")
    local_urls = {build.url for build in local_builds}
    by_url = {build.url: build for build in [*references, *local_builds]}
    ranked = rank_builds(by_url.values())
    with search:
        average_dps = ceil(fmean(build.dps for build in ranked)) if ranked else 0
        average_ehp = ceil(fmean(build.ehp for build in ranked)) if ranked else 0
        st.link_button("Открыть персонажей на poe.ninja",
                       build_search_url(league, selected, min_dps=average_dps, min_ehp=average_ehp))
        if ranked:
            dps_label = f"{average_dps:,}".replace(",", " ")
            ehp_label = f"{average_ehp:,}".replace(",", " ")
            st.caption(f"Пороги в ссылке по средним из подборки · билдов {len(ranked)} · "
                       f"DPS ≥ {dps_label} · эффективное здоровье ≥ {ehp_label}.")
        else:
            st.caption("Пороги DPS и эффективного здоровья появятся, когда в подборке будут обе метрики.")
    with st.expander("Фильтры урона и выживаемости"):
        min_dps, min_ehp = build_thresholds(ranked, league, selected)
    builds = [build for build in ranked if build.dps >= min_dps and build.ehp >= min_ehp]
    if builds:
        if len(builds) < len(ranked):
            st.caption(f"По порогам DPS и эффективного здоровья показано {len(builds)} из {len(ranked)}.")
        st.dataframe(
            [{"Персонаж": build.name, "Подкласс": build.ascendancy, "Уровень": build.level,
              "DPS": build.dps, "Эффективное здоровье": build.ehp,
              "Источник": "Добавлен вручную" if build.url in local_urls else "Готовая подборка",
              "Профиль": build.url}
             for build in builds],
            hide_index=True,
            column_config={"Профиль": st.column_config.LinkColumn(display_text="Открыть")},
        )
    elif ranked:
        st.info("Ни один билд не проходит заданные пороги DPS и эффективного здоровья.")
    else:
        st.info("Для этого класса и лиги пока нет эталонных билдов с обеими метриками.")
    return builds
