import json
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path


POOL_PATH = Path(__file__).with_name("craft_mod_weights.json")
ELIGIBILITY_PATH = Path(__file__).with_name("craft_mod_eligibility.json")
RARITIES = {"обычный": "normal", "normal": "normal", "волшебный": "magic", "magic": "magic",
            "редкий": "rare", "rare": "rare", "уникальный": "unique", "unique": "unique"}
RARITY_LABELS = {"normal": "Обычный", "magic": "Волшебный", "rare": "Редкий", "unique": "Уникальный"}
DEFENCES = {
    "броня": "STR", "armour": "STR",
    "уклонение": "DEX", "evasion rating": "DEX",
    "энергетический щит": "INT", "energy shield": "INT",
}
CLASSES = {
    "Body Armour": ("body armours", "нательные доспехи", "нательный доспех"),
    "Helmet": ("helmets", "шлемы"),
    "Gloves": ("перчатки",),
    "Boots": ("сапоги", "ботинки"),
    "Shield": ("shields", "щиты"),
    "Buckler": ("bucklers", "баклеры", "малые щиты"),
    "Focus": ("foci", "focuses", "фокусы", "средоточия"),
    "Ring": ("rings", "кольца", "кольцо"),
    "Amulet": ("amulets", "амулеты"),
    "Belt": ("belts", "пояса"),
    "Quiver": ("quivers", "колчаны"),
    "Wand": ("wands", "жезлы"),
    "Sceptre": ("sceptres", "scepters", "скипетры"),
    "Staff": ("staves", "staffs", "посохи"),
    "Warstaff": ("warstaves", "боевые посохи"),
    "Quarterstaff": ("quarterstaves", "quarterstaffs", "шесты", "боевые шесты"),
    "Bow": ("bows", "луки"),
    "Crossbow": ("crossbows", "арбалеты"),
    "Spear": ("spears", "копья"),
    "Talisman": ("talismans", "талисманы"),
    "Flail": ("flails", "цепы"),
    "Dagger": ("daggers", "кинжалы"),
    "Claw": ("claws", "когти"),
    "One Hand Mace": ("one hand maces", "одноручные булавы"),
    "Two Hand Mace": ("two hand maces", "двуручные булавы"),
    "One Hand Axe": ("one hand axes", "одноручные топоры"),
    "Two Hand Axe": ("two hand axes", "двуручные топоры"),
    "One Hand Sword": ("one hand swords", "одноручные мечи"),
    "Two Hand Sword": ("two hand swords", "двуручные мечи"),
    "Jewel": ("jewels", "самоцветы"),
    "Abyss Jewel": ("abyss jewels", "самоцветы Бездны", "самоцветы бездны"),
    "Life Flask": ("life flasks", "флаконы жизни", "флаконы здоровья"),
    "Mana Flask": ("mana flasks", "флаконы маны"),
    "Charm": ("charms", "обереги", "амулеты-обереги"),
    "Relic": ("relics", "реликвии"),
    "Waystone": ("waystones", "путевые камни", "путеводные камни", "карты"),
    "Tablet": ("tablets", "precursor tablets", "скрижали", "скрижали предтеч"),
    "Logbook": ("logbooks", "expedition logbooks", "журналы экспедиции"),
}
CLASS_ALIASES = {alias.casefold(): item_class for item_class, aliases in CLASSES.items()
                 for alias in (item_class, *aliases)}
CLASS_ALIASES.update(dict.fromkeys(("quarterstaff", "quarterstaves", "quarterstaffs", "шесты", "боевые шесты"), "Warstaff"))
DEFENCE_CLASSES = {"Body Armour", "Helmet", "Gloves", "Boots", "Shield"}
MAGIC_ONLY = {"Life Flask", "Mana Flask", "Charm", "Relic"}
ATLAS_CLASSES = {"Tablet", "Waystone"}
MAP_TIER = re.compile(r"^(?:(?:waystone|map) tier|(?:уровень|тир) (?:путев(?:ого|одного) камня|карты))\s*:\s*(\d+)", re.I)
ATLAS_METADATA = re.compile(r"^(?:item rarity|item quantity|monster(?: pack size| rarity| effectiveness)|"
                            r"pack size|waystone drop chance|uses remaining|размер групп|редкость предметов|"
                            r"количество предметов|шанс выпадения путеводных камней)\s*:", re.I)
JEWEL_BASES = {"ruby": "RUBY JEWEL", "рубин": "RUBY JEWEL",
               "emerald": "EMERALD JEWEL", "изумруд": "EMERALD JEWEL",
               "sapphire": "SAPPHIRE JEWEL", "сапфир": "SAPPHIRE JEWEL",
               "diamond": "DIAMOND JEWEL", "алмаз": "DIAMOND JEWEL"}
JEWEL_BASES.update({f"{'time-lost' if base.isascii() else 'утерянный'} {base}": f"TIME LOST {key}"
                    for base, key in tuple(JEWEL_BASES.items())})
RELIC_BASES = {
    "urn relic": "URN RELIC", "amphora relic": "AMPHORA RELIC", "vase relic": "VASE RELIC",
    "seal relic": "SEAL RELIC", "coffer relic": "COFFER RELIC", "tapestry relic": "TAPESTRY RELIC",
    "incense relic": "INCENSE RELIC",
}
RU_MODS = {
    "# to maximum life": "# к максимуму здоровья",
    "# to maximum mana": "# к максимуму маны",
    "gain # mana per enemy killed": "дарует # маны за каждого убитого врага",
    "#% to fire resistance": "#% к сопротивлению огню",
    "#% to cold resistance": "#% к сопротивлению холоду",
    "#% to lightning resistance": "#% к сопротивлению молнии",
    "#% to chaos resistance": "#% к сопротивлению хаосу",
    "#% to all elemental resistances": "#% к сопротивлению всем стихиям",
    "# to strength": "# к силе",
    "# to dexterity": "# к ловкости",
    "# to intelligence": "# к интеллекту",
    "# to accuracy rating": "# к меткости",
    "#% increased fire damage": "#% увеличение урона от огня",
    "adds # to # cold damage to attacks": "добавляет от # до # урона от холода к атакам",
    "# to armour": "# к броне",
    "#% increased armour": "#% увеличение брони",
    "# to evasion rating": "# к уклонению",
    "#% increased evasion rating": "#% увеличение уклонения",
    "# to maximum energy shield": "# к максимуму энергетического щита",
    "#% increased energy shield": "#% увеличение энергетического щита",
    "# to spirit": "# к духу",
    "#% increased rarity of items found": "#% увеличение редкости найденных предметов",
}
NON_AFFIX = re.compile(r"\((?:implicit|enchant(?:ed)?|rune|socketed|собственное(?: свойство)?|чары|руна)\)", re.I)
QUALITY_LINE = re.compile(
    r"^(?:maximum quality\b|максимальное качество\b|максимум качества\b|"
    r"(?:quality|качество)(?:\s*\([^)]*\))?\s*:|"
    r"\+?\d+(?:[.,]\d+)?%\s+(?:to maximum quality|к максимальному качеству)\b)",
    re.I,
)
AFFIX_MARKER = re.compile(r"\s*\((?:fractured|desecrated|расколотое|осквернённое свойство|оскверненное свойство)\)\s*$", re.I)
UNCRAFTABLE = {"corrupted", "mirrored", "unidentified", "осквернено", "осквернён", "осквернен",
               "отражено", "отражён", "отражен", "неопознано", "неопознанный"}
SPECIAL_RINGS = ("dusk ring", "gloam ring", "penumbra ring", "tenebrous ring",
                 "сумеречное кольцо", "кольцо полумрака", "кольцо полутени", "мрачное кольцо")


def mod_key(text):
    # Advanced clipboard text puts the possible roll range after the actual value.
    text = re.sub(r"(?<=[\d%])\s*\(\s*[+−-]?\d+(?:[.,]\d+)?%?\s*[-–—−]\s*"
                  r"[+−-]?\d+(?:[.,]\d+)?%?\s*\)", "", text)
    text = re.sub(r"[+−-]?\d+(?:[.,]\d+)?", "#", text.casefold())
    return re.sub(r"[+\s,]", "", text).replace("ё", "е")


def mod_label(name):
    return RU_MODS.get(name.casefold().lstrip("+"), name)


@dataclass(frozen=True)
class ClipboardItem:
    name: str
    pool: str
    rarity: str
    level: int
    affixes: tuple[str, ...]
    blocked: bool
    item_class: str = ""
    defences: str = ""
    map_tier: int = 0


def parse_item(text):
    blocks = [tuple(line.strip() for line in block.splitlines() if line.strip())
              for block in re.split(r"^\s*-{4,}\s*$", text, flags=re.M)]
    header = next((block for block in blocks if any(
        re.match(r"(?:редкость|rarity)\s*:", line, re.I) for line in block)), ())
    rarity_index = next((i for i, line in enumerate(header) if re.match(r"(?:редкость|rarity)\s*:", line, re.I)), -1)
    if rarity_index < 0:
        raise ValueError("Скопируй предмет целиком через Ctrl+C в игре, включая редкость и уровень предмета.")
    rarity = RARITIES.get(header[rarity_index].split(":", 1)[1].strip().casefold())
    if rarity is None:
        raise ValueError("В этой категории нет обычных префиксов и суффиксов для расчёта сфер.")
    name = header[-1] if rarity_index < len(header) - 1 else "Предмет"
    lines = [line for block in blocks for line in block]
    raw_class = next((line.split(":", 1)[1].strip().casefold() for line in header
                      if re.match(r"(?:класс предмет(?:а|ов)|item class)\s*:", line, re.I)), "")
    item_class = CLASS_ALIASES.get(raw_class, raw_class)
    if rarity == "unique":
        return ClipboardItem(name, "", rarity, 0, (), True, item_class)
    level_index = next((i for i, line in enumerate(lines) if re.match(r"(?:уровень предмета|item level)\s*:", line, re.I)), -1)
    map_tier = next((int(match[1]) for line in lines if (match := MAP_TIER.match(line))), 0)
    if level_index < 0 and item_class not in ATLAS_CLASSES:
        raise ValueError("В скопированном тексте нет уровня предмета.")
    level = int(lines[level_index].split(":", 1)[1].strip()) if level_index >= 0 else 0
    if level_index >= 0 and level < 1:
        raise ValueError("Уровень предмета должен быть положительным.")
    if item_class == "Waystone" and not map_tier:
        raise ValueError("В скопированном тексте нет тира путевого камня.")
    defences = {DEFENCES.get(line.split(":", 1)[0].strip().casefold()) for line in lines[:level_index]}
    attributes = "/".join(tag for tag in ("STR", "DEX", "INT") if tag in defences)
    pool = item_class.upper()
    if item_class == "Jewel":
        jewel_name = name.casefold().replace("time lost ", "time-lost ")
        pool = JEWEL_BASES.get(jewel_name, "")
        if not pool and rarity == "magic":
            match = next((base for base in sorted(JEWEL_BASES, key=len, reverse=True)
                          if re.search(rf"\b{re.escape(base)}\b", jewel_name)), "")
            pool = JEWEL_BASES.get(match, "")
        if not pool:
            return ClipboardItem(name, "", rarity, level, (), blocked=False, item_class="Unknown Jewel")
    if item_class == "Tablet":
        pool = name.upper()
    if item_class == "Relic":
        pool = next((key for base, key in RELIC_BASES.items() if base in name.casefold()), "")
    if item_class in DEFENCE_CLASSES and attributes:
        pool = f"{pool} ({attributes})"
    blocked = any(line.casefold().replace("ё", "е") in UNCRAFTABLE for line in lines)
    if pool == "RING" and any(special in name.casefold() for special in SPECIAL_RINGS):
        return ClipboardItem(name, "", rarity, level, (), blocked, "Special Ring")
    if any("can roll ring modifiers" in line.casefold() or "свойства колец" in line.casefold() for line in lines):
        return ClipboardItem(name, "", rarity, level, (), blocked, "Grasping Mail")
    first_affix = level_index + 1 if level_index >= 0 else sum(len(block) for block in blocks[:blocks.index(header) + 1])
    affixes = tuple(AFFIX_MARKER.sub("", line) for line in lines[first_affix:]
                    if not NON_AFFIX.search(line) and not QUALITY_LINE.match(line)
                    and not MAP_TIER.match(line) and not ATLAS_METADATA.match(line)
                    and line.casefold().replace("ё", "е") not in UNCRAFTABLE
                    and not line.startswith(("{", "[")))
    return ClipboardItem(name, pool, rarity, level, affixes if rarity != "normal" else (), blocked,
                         item_class, attributes, map_tier)


def mod_matches(text, pool, translations=None):
    key = mod_key(text)
    return [mod_id(mod) for mod in pool if key in (
        mod_key(mod["name"]), mod_key(mod_label(mod["name"])),
        mod_key((translations or {}).get(mod_key(mod["name"]), "")),
    )]


def grouped_mod_matches(lines, pool, translations):
    remaining = iter(lines)
    line = next(remaining, None)
    while line is not None:
        following = next(remaining, None)
        if following is not None:
            combined = f"{line}, {following}"
            options = mod_matches(combined, pool, translations)
            if len(options) == 1:
                yield combined, options
                line = next(remaining, None)
                continue
        yield line, mod_matches(line, pool, translations)
        line = following


@lru_cache(maxsize=1)
def load_catalog():
    catalog = json.loads(POOL_PATH.read_text(encoding="utf-8-sig"))
    eligibility = json.loads(ELIGIBILITY_PATH.read_text(encoding="utf-8-sig"))
    catalog["classes"].update(eligibility["classes"])
    catalog["pools"].update(eligibility["pools"])
    fields = catalog["tier_fields"]
    for pool in catalog["pools"].values():
        for mod in pool:
            mod["tiers"] = [dict(zip(fields, tier, strict=True)) for tier in mod["tiers"]]
    return catalog


def load_pools():
    return load_catalog()["pools"]


def load_pool_classes():
    return load_catalog()["classes"]


def pool_options(item, pools, pool_classes):
    candidates = [key for key, item_class in pool_classes.items() if item_class == item.item_class]
    if item.pool in pools and (item.item_class not in {"Wand", "Staff"}):
        return [item.pool]
    if item.defences and item.item_class in DEFENCE_CLASSES:
        required = set(item.defences.split("/"))
        matched = [key for key in candidates if
                   any(set(tags.split("/")) == required for tags in re.findall(r"\(([A-Z/]+)\)", key))]
        return matched
    return candidates


def mod_id(mod):
    return f"{mod['type']}|{mod['name']}"


@dataclass(frozen=True)
class CraftState:
    rarity: str
    level: int
    mods: tuple[str, ...]
    item_class: str = ""
    rare_limit: int = 3
    max_affixes: int = 6
    map_tier: int = 0


# Each upgrade or addition here rolls a single explicit modifier.
ACTIONS = {
    "normal": (("Сфера превращения", "magic", 1),),
    "magic": (("Сфера усиления", "magic", 1), ("Сфера царей", "rare", 1)),
    "rare": (("Сфера возвышения", "rare", 1),),
}


def available_actions(state):
    actions = []
    for label, rarity, _ in ACTIONS[state.rarity]:
        if rarity == "rare" and (state.item_class in MAGIC_ONLY or state.max_affixes <= 2):
            continue
        if label == "Сфера усиления" and len(state.mods) >= 2:
            continue
        if state.item_class in ATLAS_CLASSES:
            actions.append((label, rarity, 1, None))
            continue
        greater, perfect = (44, 70) if rarity == "magic" else (35, 50)
        actions.extend((name, rarity, floor, None) for name, floor in (
            (label, 1), (f"Большая {label.lower()}", greater), (f"Совершенная {label.lower()}", perfect),
        ) if floor <= state.level)
    if state.rarity == "rare" and state.item_class not in ATLAS_CLASSES:
        for name, rarity, floor, _ in tuple(actions):
            actions.extend((
                (f"{name} + Omen of Sinistral Exaltation", rarity, floor, "PREFIX"),
                (f"{name} + Omen of Dextral Exaltation", rarity, floor, "SUFFIX"),
            ))
    return actions


def roll_pool(pool, state, rarity, floor, force_side=None):
    if len(state.mods) >= state.max_affixes:
        return []
    limit = 1 if rarity == "magic" else state.rare_limit
    counts = {side: sum(mod_id(mod) in state.mods and mod["type"] == side for mod in pool)
              for side in ("PREFIX", "SUFFIX")}
    outcomes = []
    for mod in pool:
        if (force_side and mod["type"] != force_side) or mod_id(mod) in state.mods or counts[mod["type"]] >= limit:
            continue
        if mod.get("minMapTier", 0) > state.map_tier:
            continue
        tiers = [tier for tier in mod["tiers"] if tier["ilvl"] >= floor
                 and tier["spawnLvl"] <= (state.level or 1)
                 and (tier["weight"] is None or tier["weight"] > 0)]
        if tiers:
            weight = None if any(tier["weight"] is None for tier in tiers) else sum(tier["weight"] for tier in tiers)
            outcomes.append((mod, tiers, weight))
    return sorted(outcomes, key=lambda outcome: -(outcome[2] or 0))


def apply_outcome(state, rarity, choice):
    return replace(state, rarity=rarity, mods=(*state.mods, choice))


def top_tier_chance(outcomes, priorities=()):
    if any(weight is None for _, _, weight in outcomes):
        return None
    total_weight = sum(weight for _, _, weight in outcomes)
    if not total_weight:
        return 0.0
    target_weight = sum(
        tier["weight"]
        for mod, tiers, _ in outcomes if not priorities or mod_id(mod) in priorities
        for tier in tiers if tier["tier"] == 1
    )
    return target_weight / total_weight
