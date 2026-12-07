import base64
import gzip
import json
import math
import re
from collections import Counter
from urllib.parse import quote


ITEM_CATEGORIES = {
    "Любой тип": None,
    "Кольцо": "accessory.ring",
    "Амулет": "accessory.amulet",
    "Пояс": "accessory.belt",
    "Сапоги": "armour.boots",
    "Перчатки": "armour.gloves",
    "Шлем": "armour.helmet",
    "Нательный доспех": "armour.chest",
    "Щит": "armour.shield",
}

KNOWN_TRADE_BASES = {
    "Золотое кольцо": "Gold Ring",
    "Кольцо с рубином": "Ruby Ring",
    "Кольцо с сапфиром": "Sapphire Ring",
    "Кольцо с топазом": "Topaz Ring",
    "Кольцо с аметистом": "Amethyst Ring",
    "Кольцо с изумрудом": "Emerald Ring",
}


COMMON_STATS = {
    "максимум здоровья": "pseudo.pseudo_total_life",
    "сопротивление хаосу": "pseudo.pseudo_total_chaos_resistance",
    "сопротивление огню": "pseudo.pseudo_total_fire_resistance",
    "сопротивление холоду": "pseudo.pseudo_total_cold_resistance",
    "сопротивление молнии": "pseudo.pseudo_total_lightning_resistance",
    "скорость передвижения": "explicit.stat_2100679358",
    "скорость атаки": "explicit.stat_210067635",
    "скорость сотворения чар": "explicit.stat_2624005898",
}


STAT_ALIASES = {
    "здоровье": "максимум здоровья",
    "кмаксимумуздоровья": "максимум здоровья",
    "ксопротивлениюхаосу": "сопротивление хаосу",
    "хаосрез": "сопротивление хаосу",
    "ксопротивлениюогню": "сопротивление огню",
    "ксопротивлениюхолоду": "сопротивление холоду",
    "ксопротивлениюмолнии": "сопротивление молнии",
}

NUMBER = r"[+-]?[0-9]+(?:[.,][0-9]+)?"
LIMIT = rf"(?P<operator>>=|<=|≥|≤|>|<)?\s*(?P<first>{NUMBER})\s*%?(?:\s*[-–—]\s*(?P<last>{NUMBER})\s*%?)?\+?"
PREFIX_STAT = re.compile(rf"^{LIMIT}\s*(?P<name>[^\W\d_].*)$")
SUFFIX_STAT = re.compile(rf"^(?P<name>[^\W\d_].*?)\s*{LIMIT}$")
ADDED_DAMAGE_STAT = re.compile(
    rf"^(Добавляет\s+от)\s+({NUMBER})\s+до\s+({NUMBER})\s+(урона\b.+)$",
    re.IGNORECASE,
)


def stat_key(text):
    return "".join(text.casefold().split()).replace("ё", "е")


def parse_trade_stats(text, selected_names=()):
    parsed = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        line = line.strip()
        key = stat_key(line)
        copied_value = False
        if "|" in line:
            name, *bounds = [part.strip() for part in line.split("|")]
        elif key in selected_names or trade_stat_id(line.casefold()):
            name, bounds = line, []
        elif match := ADDED_DAMAGE_STAT.fullmatch(line):
            prefix, low, high, suffix = match.groups()
            low, high = (float(value.replace(",", ".")) for value in (low, high))
            if low > high:
                raise ValueError(f"Строка {number}: нижняя граница урона больше верхней.")
            name, bounds = f"{prefix} # до # {suffix}", [str((low + high) / 2)]
            copied_value = True
        elif match := PREFIX_STAT.fullmatch(line) or SUFFIX_STAT.fullmatch(line):
            name = match["name"].strip()
            first, last = match["first"], match["last"]
            copied_value = not match["operator"] and not last and key.startswith(stat_key(first))
            if match["operator"] in ("<=", "≤", "<"):
                bounds = ["", first]
            else:
                bounds = [first, last or ""]
        else:
            name, bounds = line, []
        if not any(char.isalpha() for char in name) or len(bounds) > 2:
            raise ValueError(f"Строка {number}: укажи название свойства и при необходимости его границы.")
        values = {}
        for key, raw in zip(("min", "max"), bounds):
            raw = raw.strip().removesuffix("%").strip()
            if not raw:
                continue
            try:
                value = float(raw.replace(",", "."))
                if not math.isfinite(value):
                    raise ValueError
            except ValueError:
                raise ValueError(f"Строка {number}: граница должна быть числом.") from None
            values[key] = value
        if values.get("min", -math.inf) > values.get("max", math.inf):
            raise ValueError(f"Строка {number}: укажи допустимый диапазон.")
        parsed.append((number, stat_key(name), values, copied_value))

    occurrences = Counter(key for _, key, _, _ in parsed)
    copied_pairs = Counter(key for _, key, _, copied in parsed if copied)
    bounds_by_name = {}
    for number, key, values, _ in parsed:
        if occurrences[key] == copied_pairs[key] == 2 and key not in selected_names:
            implicit = f"implicit:{key}"
            key = f"explicit:{key}" if implicit in bounds_by_name else implicit
        if key in bounds_by_name:
            raise ValueError(f"Строка {number}: свойство уже указано выше.")
        bounds_by_name[key] = values
    return bounds_by_name


def trade_stat_id(name):
    identifier = name.rsplit("[", 1)[-1].removesuffix("]")
    if re.fullmatch(r"[a-z]+\.(?:stat_\d+|pseudo_[a-z0-9_]+)", identifier):
        return identifier
    alias = STAT_ALIASES.get(name)
    if alias:
        return COMMON_STATS[alias]
    return next((stat_id for label, stat_id in COMMON_STATS.items() if stat_key(label) == name), None)


def stat_suggestions(payload=None):
    if payload is None:
        labels = [*COMMON_STATS, *STAT_ALIASES]
        return [{"label": label.capitalize(), "insert": label} for label in labels]

    options = []
    for group in payload["result"]:
        for entry in group["entries"]:
            label = " ".join(re.sub(r"[+-]?\s*#%?", "", entry["text"]).split())
            if label:
                options.append({"label": label, "group": group["label"], "insert": label, "id": entry["id"]})
    return options


def catalog_stat_ids(payload):
    by_name = {}
    for group in payload["result"]:
        for entry in group["entries"]:
            name = stat_key(entry["text"])
            by_name.setdefault(name, set()).add(entry["id"])
            by_name.setdefault(f"{entry['type']}:{name}", set()).add(entry["id"])
            plain_name = stat_key(re.sub(r"[+-]?#%?", "", entry["text"]))
            by_name.setdefault(plain_name, set()).add(entry["id"])
            by_name.setdefault(f"{entry['type']}:{plain_name}", set()).add(entry["id"])
    return by_name


def trade_base_options(payload, host):
    options = {}
    for group in payload["result"]:
        for entry in group["entries"]:
            base, name = entry.get("type", ""), entry.get("name")
            if name and (entry.get("flags") or {}).get("unique"):
                item = (base, host, name)
                options.setdefault(name, item)
                if title := entry.get("text"):
                    options.setdefault(title, item)
            elif base and not name:
                item = (base, host, None)
                options[entry.get("text") or base] = item
                options.setdefault(base, item)
    return options


def resolve_trade_base(text, titles):
    text = text.strip()
    key = stat_key(text)
    for russian, english in KNOWN_TRADE_BASES.items():
        if key in (stat_key(russian), stat_key(english)):
            return english, "www.pathofexile.com", None
    for label, result in titles.items():
        if stat_key(label) == key:
            return result
    host = "ru.pathofexile.com" if re.search(r"[\u0400-\u04ff]", text) else "www.pathofexile.com"
    return text, host, None


def rare_trade_url(league, category, filters, base_type="", unique_name=None):
    item_filters = {"rarity": {"option": "unique" if unique_name else "rare"}}
    if category:
        item_filters["category"] = {"option": category}
    query = {
        "status": {"option": "any"},
        "stats": [{"type": "and", "filters": [
            {"id": stat_id, "value": bounds} if bounds else {"id": stat_id}
            for stat_id, bounds in filters.items()
        ]}],
        "filters": {"type_filters": {"filters": item_filters}},
    }
    if base_type:
        query["type"] = base_type
    if unique_name:
        query["name"] = unique_name
    packed = gzip.compress(json.dumps(query, separators=(",", ":"), allow_nan=False).encode(), mtime=0)
    code = base64.urlsafe_b64encode(packed).decode("ascii").rstrip("=")
    return f"https://ru.pathofexile.com/trade2/search/poe2/{quote(league, safe='')}/{code}"
