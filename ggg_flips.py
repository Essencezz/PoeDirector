import base64
import json
import re
from functools import lru_cache
from fractions import Fraction
from pathlib import Path
from urllib.parse import quote

from theoretical import Rate


# Keys are GGG market item IDs. Art filenames can differ from item IDs.
CURRENCY_ART = {
    "CurrencyModValues": ("Divine Orb", "Currency/CurrencyModValues", "2986e220b3"),
    "CurrencyAddModToRare": ("Exalted Orb", "Currency/CurrencyAddModToRare", "ad7c366789"),
    "CurrencyRerollRare": ("Chaos Orb", "Currency/CurrencyRerollRare", "c0ca392a78"),
    "CurrencyDuplicate": ("Mirror of Kalandra", "Currency/CurrencyDuplicate", "26bc31680e"),
    "AnnullOrb": ("Orb of Annulment", "Currency/AnnullOrb", "2daba8ccca"),
    "CurrencyVaal": ("Vaal Orb", "Currency/CurrencyVaal", "72bc84396c"),
    "HinekorasLock": ("Hinekora's Lock", "Currency/HinekorasLock", "ab2163ae06"),
    "CurrencyAddSkillGemSocket4": ("Greater Jeweller's Orb", "Currency/CurrencyRerollSocketNumbers02", "7dd6ee75be"),
    "CurrencyAddSkillGemSocket5": ("Perfect Jeweller's Orb", "Currency/CurrencyRerollSocketNumbers03", "ac6398e6a0"),
    "CurrencyCorrupt": ("Vaal Orb", "Currency/CurrencyVaal", "72bc84396c"),
    "OmenOnDeathPreventExpLoss": ("Omen of Amelioration", "Currency/Omens/VoodooOmens3Blue", None),
    "OmenOnAnnulRemoveAbyssMod": ("Omen of Light", "Currency/Omens/OmenOnAnnulRemoveAbyssMod", "eb39bcb3d7"),
    "OmenOnChaosPrefix": ("Omen of Sinistral Erasure", "Currency/Omens/VoodooOmens2Dark", "0cfa6959be"),
    "OmenOnAbyssRerollOptions": ("Omen of Abyssal Echoes", "Currency/Omens/OmenOnAbyssRerollOptions", "9690f99016"),
    "RuneUpgrade": ("Masterwork Rune", "Currency/Expedition2/UpgradeRune", "3f224b0821"),
    "SupportGemGarukhansResolve": ("Garukhan's Resolve", "Gems/New/NewSupport/Lineage/Garukhan", "392773e9fd"),
    "SkillGemUncut": ("Uncut Skill Gem", "Gems/UncutSkillGem", None),
    "ReservationGemUncut": ("Uncut Spirit Gem", "Gems/UncutSkillGemBuff", None),
    "SupportGemUncut": ("Uncut Support Gem", "Gems/UncutSupportGem", "d1ffe1c951"),
}


def currency_details(item):
    key = item.rsplit("/", 1)[-1]
    gem = re.fullmatch(r"(SkillGemUncut|ReservationGemUncut|SupportGemUncut)([0-9]+)", key)
    art = CURRENCY_ART.get(gem[1] if gem else key)
    if not art:
        return key, None, None
    name, path, signature = art
    return (f"{name} (Level {gem[2]})" if gem else name), path, signature


@lru_cache(maxsize=1)
def bundled_names():
    path = Path(__file__).with_name("currency_names.json")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def catalog_items(payload):
    records = payload if isinstance(payload, list) else payload.get("data", []) if isinstance(payload, dict) else []
    names, icons = {}, {}
    for record in records:
        if not isinstance(record, dict):
            continue
        item_id, name = record.get("id"), record.get("name")
        if (isinstance(item_id, str) and item_id.startswith("Metadata/Items/")
                and isinstance(name, str) and name.strip() and not name.startswith("[DNT]")):
            names[item_id] = name.strip()
            fields = record.get("ext")
            visual = fields.get("visual_identity") if isinstance(fields, dict) else None
            path = visual.get("dds_file") if isinstance(visual, dict) else None
            if isinstance(path, str) and re.fullmatch(r"Art/2DItems/(?:[^/]+/)*[^/]+\.dds", path, re.IGNORECASE):
                icons[item_id] = f"https://cdn.poe2db.tw/image/{quote(path[:-4], safe='/')}.webp"
    if not names:
        raise ValueError("Каталог предметов пуст или имеет неизвестный формат.")
    return names, icons


def english_currency_name(item, names=None):
    if names and item in names:
        return names[item]
    if item in bundled_names():
        return bundled_names()[item]
    label, path, _ = currency_details(item)
    if path:
        return label
    words = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|(?<=[a-zA-Z])(?=[0-9])",
                   " ", label.replace("_", " "))
    return " ".join(words.split())


@lru_cache(maxsize=1)
def russian_names():
    path = Path(__file__).with_name("currency_names_ru.json")
    return json.loads(path.read_text(encoding="utf-8"))


def currency_name(item, names=None):
    labels = russian_names()
    if name := labels["by_id"].get(item):
        return name
    english = english_currency_name(item, names)
    return labels["by_name"].get(" ".join(english.casefold().split()), english)


@lru_cache(maxsize=1)
def bundled_icons():
    path = Path(__file__).with_name("currency_art.json")
    return json.loads(path.read_text(encoding="utf-8"))


def currency_icon(item, icons=None):
    bundled = bundled_icons().get(item)
    if bundled and bundled.startswith("https://web.poecdn.com/"):
        return bundled
    if icons and item in icons:
        return icons[item]
    if bundled:
        return bundled
    _, path, signature = currency_details(item)
    if not path:
        return None
    if not signature:
        return f"https://cdn.poe2db.tw/image/Art/2DItems/{path}.webp"
    request = [25, 14, {"f": f"2DItems/{path}", "scale": 1, "realm": "poe2"}]
    encoded = base64.urlsafe_b64encode(json.dumps(request, separators=(",", ":")).encode())
    filename = path.rsplit("/", 1)[-1]
    return f"https://web.poecdn.com/gen/image/{encoded.decode().rstrip('=')}/{signature}/{filename}.png"


def latest_markets(db, league, cutoff, boundary):
    return db.execute("""
        SELECT s.* FROM stats AS s
        JOIN (
            SELECT item, unit, MAX(seen) AS seen FROM stats
            WHERE league=? AND source='GGG' AND seen>=? AND seen<?
            GROUP BY item, unit
        ) latest USING (item, unit, seen)
        WHERE s.league=? AND s.source='GGG'
    """, (league, cutoff, boundary, league)).fetchall()


def markets_against(markets, base, names=None):
    for market in markets:
        first, second = market["item"], market["unit"]
        if base not in (first, second):
            continue
        item = second if base == first else first
        volumes = json.loads(market["raw"])["volume_traded"]
        item_volume, base_volume = volumes.get(item), volumes.get(base)
        if not item_volume or not base_volume:
            continue
        yield {
            "item": item, "unit": base, "name": currency_name(item, names),
            "category": market["category"], "seen": market["seen"],
            "price": Fraction(base_volume, item_volume), "volume": base_volume,
        }


def historical_rates(markets):
    for market in markets:
        first, second = market["item"], market["unit"]
        volumes = json.loads(market["raw"])["volume_traded"]
        paid, received = volumes.get(first), volumes.get(second)
        if first == second or not paid or not received:
            continue
        rate = Fraction(received, paid)
        yield Rate(first, second, rate, market["seen"], "GGG", paid)
        yield Rate(second, first, 1 / rate, market["seen"], "GGG", received)


ROUTE_VOLUME_SHARE = 50


def route_market_history(markets, boundary, hours):
    """Build comparable route quotes for each completed hour."""
    history = {boundary - 3600 * offset: {} for offset in range(1, hours + 1)}
    prices = {(edge.seen, edge.give, edge.get): edge for edge in historical_rates(markets)}
    for (hour, give, get), latest in prices.items():
        if hour not in history:
            continue
        previous = prices.get((hour - 3600, give, get))
        change = latest.rate / previous.rate - 1 if previous else None
        safe_rate = latest.rate * Fraction(97, 100)
        if previous and latest.rate > previous.rate:
            safe_rate = min(safe_rate, (latest.rate + previous.rate) / 2)
        volume = latest.max_input
        max_input = volume * ROUTE_VOLUME_SHARE // 100
        history[hour][give, get] = Rate(give, get, safe_rate, hour, "GGG", max_input, volume, change)
    return history


def route_market_rates(markets, boundary):
    return (edge for edge in route_market_history(markets, boundary, 1)[boundary - 3600].values()
            if edge.max_input)


EXALTED_ORB = "Metadata/Items/Currency/CurrencyAddModToRare"
DIVINE_ORB = "Metadata/Items/Currency/CurrencyModValues"
PRICE_HISTORY_HOURS = 24


def route_price_history(db, league, items, boundary):
    cutoff = boundary - PRICE_HISTORY_HOURS * 3600
    lookup_items = sorted({DIVINE_ORB, EXALTED_ORB, *items})
    placeholders = ",".join("?" for _ in lookup_items)
    markets = db.execute(f"""
        SELECT item, unit, seen, raw FROM stats
        WHERE league=? AND source='GGG' AND seen>=? AND seen<?
          AND item IN ({placeholders}) AND unit IN ({placeholders})
        ORDER BY seen
    """, (league, cutoff, boundary, *lookup_items, *lookup_items))
    hourly = {}
    for rate in historical_rates(markets):
        hourly.setdefault(rate.seen, {})[rate.give, rate.get] = rate.rate

    history = {}
    for item in items:
        points = []
        for hour, rates in hourly.items():
            if item == DIVINE_ORB:
                if rate := rates.get((DIVINE_ORB, EXALTED_ORB)):
                    points.append((hour, rate, False))
                continue
            if direct := rates.get((item, DIVINE_ORB)):
                points.append((hour, direct, False))
            elif (price := rates.get((item, EXALTED_ORB))) and (conversion := rates.get((EXALTED_ORB, DIVINE_ORB))):
                points.append((hour, price * conversion, True))
        history[item] = points
    return history


def popular_price_history(db, league, boundary, limit=10, *, hours=PRICE_HISTORY_HOURS):
    cutoff = boundary - hours * 3600
    markets = db.execute("""
        SELECT item, unit, seen, raw FROM stats
        WHERE league=? AND source='GGG' AND seen>=? AND seen<?
        ORDER BY seen, item, unit
    """, (league, cutoff, boundary))
    hourly = {}
    for rate in historical_rates(markets):
        hourly.setdefault(rate.seen, {})[rate.give, rate.get] = rate

    turnover, history = {}, {}
    for hour, rates in hourly.items():
        quotes = {item: rate.rate for (item, unit), rate in rates.items() if unit == DIVINE_ORB}
        quotes[DIVINE_ORB] = Fraction(1)
        for item, price in quotes.items():
            if item == DIVINE_ORB:
                divine_rate = rates.get((DIVINE_ORB, EXALTED_ORB))
                if divine_rate is None:
                    continue
                price = divine_rate.rate
            history.setdefault(item, []).append((hour, price, False))

        for (item, unit), rate in rates.items():
            if item >= unit:
                continue
            if item in quotes:
                volume = rate.max_input * quotes[item]
            elif unit in quotes:
                volume = rates[unit, item].max_input * quotes[unit]
            else:
                continue
            for currency in (item, unit):
                turnover[currency] = turnover.get(currency, 0) + volume

    if limit is None:
        for rates in hourly.values():
            for item, _ in rates:
                history.setdefault(item, [])
    ranked = sorted(history, key=lambda item: (-turnover.get(item, 0), item))
    return [(item, history[item]) for item in ranked[:limit]]
