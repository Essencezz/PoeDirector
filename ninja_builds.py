import base64
import binascii
import json
import math
import re
import zlib
from dataclasses import asdict, dataclass
from datetime import date
from pathlib import Path
from urllib.parse import unquote, urlencode, urlsplit
from xml.etree import ElementTree


CLASSES = {
    "Warrior": ("Воин", "shield"), "Ranger": ("Следопыт", "my_location"),
    "Witch": ("Ведьма", "skull"), "Sorceress": ("Чародейка", "bolt"),
    "Mercenary": ("Наёмник", "target"), "Monk": ("Монах", "self_improvement"),
    "Huntress": ("Охотница", "arrow_upward"), "Druid": ("Друид", "park"),
    "Duelist": ("Дуэлянт", "swords"), "Shadow": ("Тень", "visibility_off"),
}
ASCENDANCIES = {
    "Warrior": ("Titan", "Warbringer", "Smith of Kitava"),
    "Ranger": ("Deadeye", "Pathfinder"),
    "Witch": ("Infernalist", "Blood Mage", "Lich", "Abyssal Lich"),
    "Sorceress": ("Stormweaver", "Chronomancer", "Disciple of Varashta"),
    "Mercenary": ("Witchhunter", "Gemling Legionnaire", "Tactician"),
    "Monk": ("Invoker", "Acolyte of Chayula", "Martial Artist"),
    "Huntress": ("Amazon", "Ritualist", "Spirit Walker"),
    "Druid": ("Oracle", "Shaman"),
    "Duelist": ("Knight", "Master-at-Arms"),
    "Shadow": ("Assassin", "Infiltrator"),
}
MIN_BUILD_LEVEL = 95
SIZE_LIMIT = 4_000_000
PROFILE = re.compile(r"/poe2/builds/([\w-]+)/character/([^/]+)/([^/]+)/?", re.ASCII)
REFERENCE_CATALOG = Path(__file__).with_name("ninja_reference_builds.json")


@dataclass(frozen=True)
class Build:
    url: str
    name: str
    character_class: str
    ascendancy: str
    level: int
    dps: float | None
    ehp: float | None
    equipment: dict[str, str]


def league_slug(league):
    words = re.sub(r"[^a-z0-9 ]", "", league.casefold()).split()
    modes = {"hardcore": "hc", "hc": "hc", "ssf": "ssf"}
    base = "".join(word for word in words if word not in modes)
    selected_modes = {modes[word] for word in words if word in modes}
    return base + "".join(mode for mode in ("hc", "ssf") if mode in selected_modes)


def build_search_url(league, character_class, *, min_dps=0, min_ehp=0):
    classes = ",".join((character_class, *ASCENDANCIES[character_class]))
    query = {"class": classes, "min-level": MIN_BUILD_LEVEL}
    if min_dps:
        query["min-dps"] = min_dps
    if min_ehp:
        query["min-ehp"] = min_ehp
    return f"https://poe.ninja/poe2/builds/{league_slug(league)}?{urlencode(query)}"


def decode_export(value):
    value = value.strip()
    if len(value) > SIZE_LIMIT:
        raise ValueError("Экспорт слишком большой.")
    try:
        if value.startswith("<"):
            raw = value.encode()
        else:
            code = "".join(value.split())
            compressed = base64.b64decode(code + "=" * (-len(code) % 4), altchars=b"-_", validate=True)
            decoder = zlib.decompressobj()
            raw = decoder.decompress(compressed, SIZE_LIMIT + 1)
            if not decoder.eof:
                raise ValueError()
        if len(raw) > SIZE_LIMIT or re.search(rb"<!\s*(?:DOCTYPE|ENTITY)\b", raw, re.I):
            raise ValueError()
        root = ElementTree.fromstring(raw)
    except (ValueError, binascii.Error, zlib.error, ElementTree.ParseError):
        raise ValueError("Вставь код экспорта PoB 2 или содержимое сохранённого XML.") from None
    if root.tag != "PathOfBuilding2":
        raise ValueError("Нужен экспорт Path of Building для PoE 2.")
    return root


def parse_build(profile, export, league, character_class, profile_dps=0, profile_ehp=0):
    url = urlsplit(profile.strip())
    matched = PROFILE.fullmatch(url.path)
    if url.scheme != "https" or url.netloc != "poe.ninja" or not matched:
        raise ValueError("Вставь ссылку на персонажа с poe.ninja.")
    if league_slug(matched[1]) != league_slug(league):
        raise ValueError("Лига ссылки отличается от выбранной в калькуляторе.")
    root = decode_export(export)
    build = root.find("Build")
    items = root.find("Items")
    if build is None or items is None:
        raise ValueError("В экспорте отсутствуют данные персонажа или экипировка.")
    if build.get("className") != character_class:
        raise ValueError("Класс в экспорте отличается от выбранного.")
    level = build.get("level", "")
    if not level.isdecimal() or not MIN_BUILD_LEVEL <= int(level) <= 100:
        raise ValueError(f"Нужен персонаж уровня {MIN_BUILD_LEVEL}–100.")
    stats = {stat.get("stat"): stat.get("value", "") for stat in build.findall("PlayerStat")}

    def metric(*keys):
        for key in keys:
            try:
                value = float(stats.get(key, ""))
            except ValueError:
                continue
            if math.isfinite(value) and value > 0:
                return value
        return None

    item_set = next((entry for entry in items.findall("ItemSet")
                     if entry.get("id") == items.get("activeItemSet", "1")), items)
    raw_items = {entry.get("id"): entry.text.strip() for entry in items.findall("Item") if entry.text}
    equipment = {}
    second_set = item_set.get("useSecondWeaponSet", items.get("useSecondWeaponSet")) == "true"
    for slot in item_set.findall("Slot"):
        name, raw = slot.get("name", ""), raw_items.get(slot.get("itemId"))
        if raw and (not name.startswith("Weapon ") or name.endswith(" Swap") == second_set):
            equipment[name.removesuffix(" Swap")] = raw
    if not equipment:
        raise ValueError("В активном наборе PoB нет экипировки.")
    return Build(url._replace(path=url.path.rstrip("/"), query="", fragment="").geturl(),
                 unquote(matched[3]), character_class, build.get("ascendClassName", ""), int(level),
                 metric("FullDPS", "CombinedDPS", "TotalDPS") or profile_dps or None,
                 metric("TotalEHP") or profile_ehp or None, equipment)


def save_build(db, league, build):
    with db:
        db.execute("""INSERT INTO craft_ninja_builds (league, url, class, build) VALUES (?, ?, ?, ?)
                      ON CONFLICT(league, url) DO UPDATE SET class=excluded.class, build=excluded.build""",
                   (league, build.url, build.character_class, json.dumps(asdict(build), ensure_ascii=False)))


def ranked_builds(db, league, character_class, min_dps=0, min_ehp=0):
    rows = db.execute("SELECT build FROM craft_ninja_builds WHERE league=? AND class=?",
                      (league, character_class))
    builds = [Build(**json.loads(row[0])) for row in rows]
    return rank_builds(builds, min_dps, min_ehp), sum(not (b.dps and b.ehp) for b in builds)


def rank_builds(builds, min_dps=0, min_ehp=0):
    comparable = [b for b in builds if b.dps and b.ehp and b.dps >= min_dps and b.ehp >= min_ehp]
    if not comparable:
        return []
    max_dps = max(b.dps for b in comparable)
    max_ehp = max(b.ehp for b in comparable)
    comparable.sort(key=lambda b: (-(b.dps / max_dps) * (b.ehp / max_ehp), -b.level, b.name.casefold()))
    return comparable


def reference_builds(league, character_class):
    try:
        catalog = json.loads(REFERENCE_CATALOG.read_text(encoding="utf-8"))
        collection = catalog.get(league_slug(league), {}).get(character_class)
        if collection is None:
            return None, []
        reviewed_on = date.fromisoformat(collection["reviewed_on"])
        builds = {}
        for entry in collection["builds"]:
            dps, ehp = (float(entry.get(key, 0)) for key in ("dps", "ehp"))
            if not all(math.isfinite(value) and value >= 0 for value in (dps, ehp)):
                raise ValueError()
            build = parse_build(entry["profile"], entry["export"], league, character_class, dps, ehp)
            if not (build.dps and build.ehp):
                raise ValueError()
            builds[build.url] = build
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise ValueError("Не удалось прочитать готовую подборку билдов.") from exc
    return reviewed_on, rank_builds(builds.values())


def rare_affixes(raw):
    lines = raw.splitlines()
    if not lines or lines[0].strip().casefold() != "rarity: rare":
        return ()
    for index, line in enumerate(lines):
        match = re.fullmatch(r"Implicits:\s*(\d+)", line.strip(), re.I)
        if match:
            return tuple(re.sub(r"^(?:\{[^}]*\})+", "", text.strip())
                         for text in lines[index + 1 + int(match[1]):] if text.strip())
    return ()


def comparable_equipment(build, item):
    fixed_slots = {"Ring": ("Ring 1", "Ring 2", "Ring 3"),
                   "Amulet": ("Amulet",), "Body Armour": ("Body Armour",),
                   "Helmet": ("Helmet",), "Gloves": ("Gloves",),
                   "Boots": ("Boots",), "Belt": ("Belt",)}
    for slot, raw in build.equipment.items():
        if item.item_class in fixed_slots:
            if slot not in fixed_slots[item.item_class]:
                continue
        else:
            # PoB shares weapon and off-hand slots between multiple item classes.
            header = raw.splitlines()[:3]
            if len(header) < 3 or header[-1].strip().casefold() != item.name.casefold():
                continue
        if affixes := rare_affixes(raw):
            yield slot, affixes
