from dataclasses import dataclass
from collections import Counter
import re

from trade_search import STAT_ALIASES, parse_trade_stats, stat_key


ITEM_TYPES = ("Кольцо", "Амулет", "Пояс", "Нательный доспех", "Шлем", "Сапоги", "Перчатки", "Щит")
JEWELLERY = frozenset(ITEM_TYPES[:3])
ARMOUR = frozenset(ITEM_TYPES[3:])

# Ordinary affixes. Special bases and crafted affix pools can differ.
MODIFIERS = {
    "максимум здоровья": ("префикс", JEWELLERY | ARMOUR),
    "максимум маны": ("префикс", JEWELLERY | {"Шлем", "Сапоги", "Перчатки", "Щит"}),
    "сопротивление хаосу": ("суффикс", JEWELLERY | ARMOUR),
    "сопротивление огню": ("суффикс", JEWELLERY | ARMOUR),
    "сопротивление холоду": ("суффикс", JEWELLERY | ARMOUR),
    "сопротивление молнии": ("суффикс", JEWELLERY | ARMOUR),
    "ксопротивлениювсемстихиям": ("суффикс", {"Кольцо", "Амулет"}),
    "к меткости": ("префикс", {"Кольцо", "Амулет", "Шлем", "Перчатки"}),
    "к силе": ("суффикс", JEWELLERY | ARMOUR),
    "к ловкости": ("суффикс", JEWELLERY | ARMOUR),
    "к интеллекту": ("суффикс", JEWELLERY | ARMOUR),
    "увеличение урона от огня": ("префикс", {"Кольцо"}),
    "добавляет от # до # урона от холода к атакам": ("префикс", {"Кольцо", "Перчатки"}),
    "скорость передвижения": ("префикс", {"Сапоги"}),
    "увеличение скорости передвижения": ("префикс", {"Сапоги"}),
}
MODIFIERS = {stat_key(name): rule for name, rule in MODIFIERS.items()}
BASE_IMPLICITS = {
    "кметкости": ("Кольцо с изумрудом (Emerald Ring)", 120, 160),
    "сопротивлениехаосу": ("Кольцо с аметистом (Amethyst Ring)", 7, 13),
    "ксопротивлениювсемстихиям": ("Призматическое кольцо (Prismatic Ring)", 7, 10),
}
ACCURACY_TIERS = ((1, 32), (11, 60), (18, 84), (26, 123), (36, 167), (48, 236), (58, 346), (67, 450))
IMPLICIT_MARKER = re.compile(r"\s*\((?:implicit|собственное(?: свойство)?)\)\s*$", re.IGNORECASE)


@dataclass(frozen=True)
class Essence:
    name: str
    low: int
    high: int
    ingredient: str = ""


@dataclass(frozen=True)
class Target:
    text: str
    key: str
    bounds: dict
    implicit: bool


def craft_targets(text):
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        clean, marked = IMPLICIT_MARKER.subn("", line)
        if not clean.strip():
            raise ValueError("Добавь название перед отметкой «собственное».")
        name, bounds = next(iter(parse_trade_stats(clean).items()))
        rows.append((clean, stat_key(STAT_ALIASES.get(name, name)), bounds, bool(marked)))
    counts = Counter(key for _, key, _, _ in rows)
    marked_keys = {key for _, key, _, marked in rows if marked}
    explicit_keys, implicit_keys = set(), set()
    targets = []
    for line, key, bounds, marked in rows:
        # A repeated pasted line lists the base implicit before the explicit roll.
        implicit = marked or (counts[key] == 2 and key not in marked_keys and key not in implicit_keys)
        seen = implicit_keys if implicit else explicit_keys
        if key in seen:
            raise ValueError(f"Свойство «{line}» указано несколько раз.")
        seen.add(key)
        targets.append(Target(line, key, bounds, implicit))
    return targets


def essence_options(item_type, key):
    if key == "сопротивлениехаосу":
        return (
            Essence("Малая сущность гибели (Lesser Essence of Ruin)", 4, 7),
            Essence("Сущность гибели (Essence of Ruin)", 8, 11),
            Essence("Большая сущность гибели (Greater Essence of Ruin)", 16, 19, "Сущность гибели"),
        )
    if key == "максимумздоровья":
        if item_type == "Кольцо":
            return (Essence("Сущность тела (Essence of the Body)", 70, 84),)
        low, high = (100, 119) if item_type in {"Пояс", "Нательный доспех", "Шлем", "Щит"} else (85, 99)
        return (Essence("Большая сущность тела (Greater Essence of the Body)", low, high, "Сущность тела"),)
    return ()


def craft_plan(item_type, base, text):
    targets = craft_targets(text)
    if not targets:
        raise ValueError("Вставь хотя бы одно целевое свойство.")
    if sum(not target.implicit for target in targets) > 6:
        raise ValueError("У обычного редкого предмета максимум шесть явных свойств.")

    warnings, steps, affixes = [], [], []
    bases = set()
    base_level = 0
    for target in targets:
        if target.implicit:
            match = BASE_IMPLICITS.get(target.key) if item_type == "Кольцо" else None
            if match:
                base_name, low, high = match
                if target.bounds.get("min", low) <= high and target.bounds.get("max", high) >= low:
                    bases.add(base_name)
                    continue
            warnings.append(f"Проверь, что у белой базы уже есть нужное собственное свойство: {target.text}.")
            continue
        side, types = MODIFIERS.get(target.key, ("", ()))
        if item_type not in types:
            warnings.append(f"Для свойства «{target.text}» на выбранном типе подтверждённого шага пока нет.")
            continue
        if target.key == "кметкости" and item_type in {"Кольцо", "Амулет"}:
            floor = target.bounds.get("min", 0)
            level = next((level for level, ceiling in ACCURACY_TIERS if floor <= ceiling), None)
            if level is None:
                warnings.append(f"Обычный префикс меткости на этой базе не достигает значения «{target.text}».")
                continue
            base_level = max(base_level, level)
        affixes.append((target, side))

    if len(bases) > 1:
        raise ValueError("Подтверждённые собственные свойства указывают на разные базы кольца.")
    if any(sum(side == slot for _, side in affixes) > 3 for slot in ("префикс", "суффикс")):
        raise ValueError("Для обычной базы нужно уложиться в три префикса и три суффикса.")

    suggested_base = next(iter(bases), "")
    level_tip = f"Для целевой меткости нужен уровень предмета {base_level} или выше. " if base_level > 1 else ""
    steps.append(("Белая база", f"Возьми обычный предмет: {base or suggested_base or item_type}. "
                  f"{level_tip}Проверь уровень предмета для остальных тиров. "
                  "Собственные свойства должны быть на базе изначально."))
    if suggested_base and base and not any(stat_key(base) == stat_key(name.strip(" )")) for name in suggested_base.split("(")):
        warnings.append(f"Для собственного свойства подходит {suggested_base}. Сверь его с выбранной базой.")
    if not affixes:
        if warnings:
            return steps, warnings, ""
        steps.append(("Сфера алхимии (Orb of Alchemy)",
                      "Превращает белую базу в редкую и добавляет четыре случайных свойства."))
        return steps, warnings, ""

    candidates = []
    for target, _ in affixes:
        for essence in essence_options(item_type, target.key):
            low = target.bounds.get("min", essence.low)
            high = target.bounds.get("max", essence.high)
            if low <= essence.high and high >= essence.low:
                covers_roll = low <= essence.low and high >= essence.high
                candidates.append((covers_roll, essence, target))
    chosen = max(candidates, key=lambda candidate: candidate[0], default=None)
    reserved = chosen[2] if chosen else None
    remaining = [(target, side) for target, side in affixes if target != reserved]
    first = remaining.pop(0) if remaining else None
    transmute = ("На новой белой базе повторяй, пока не выпадет «"
                 + first[0].text + "». При промахе сохрани валюту и возьми другую белую базу."
                 if first else "Сделай предмет магическим. Если выпадет свойство из группы выбранной эссенции, возьми новую базу.")
    steps.append(("Сфера превращения (Orb of Transmutation)", transmute))
    second = next((entry for entry in remaining if entry[1] != first[1]), None) if first else None
    if second:
        steps.append(("Сфера усиления (Orb of Augmentation)",
                      f"На магическом предмете пробуй получить «{second[0].text}». "
                      "Если выпало другое свойство, реши, стоит ли продолжать с этой базой."))
        remaining.remove(second)

    recipe = ""
    if chosen:
        covers_roll, essence, target = chosen
        check = "Весь диапазон подходит." if covers_roll else "Проверь числовой бросок перед следующим шагом."
        steps.append((essence.name, f"Превращает магический предмет в редкий и добавляет «{target.text}» "
                      f"с броском {essence.low}–{essence.high}. {check}"))
        if essence.ingredient:
            recipe = f"На станке перековки: 3 × «{essence.ingredient}» → 1 × «{essence.name}»."
    else:
        roll = (" Пробуй получить «" + "» или «".join(target.text for target, _ in remaining) + "»."
                if remaining else "")
        steps.append(("Сфера царей (Regal Orb)", "Превращает магический предмет в редкий и добавляет случайное свойство." + roll))
    if remaining:
        steps.append(("Сфера возвышения (Exalted Orb)",
                      "Пробуй добрать недостающие свойства: " + "; ".join(target.text for target, _ in remaining)
                      + ". После каждого броска проверяй свойства и свободные места. Если нужный префикс или суффикс "
                      "больше некуда поставить, остановись и начни с другой базы."))
    return steps, warnings, recipe
