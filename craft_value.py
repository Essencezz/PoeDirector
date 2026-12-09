import json
import time

from craft_simulator import mod_id, top_tier_chance
from ggg_flips import DIVINE_ORB, EXALTED_ORB, PRICE_HISTORY_HOURS

CURRENCY_IDS = {
    "Сфера превращения": "Metadata/Items/Currency/CurrencyUpgradeToMagic",
    "Сфера усиления": "Metadata/Items/Currency/CurrencyAddModToMagic",
    "Сфера царей": "Metadata/Items/Currency/CurrencyUpgradeMagicToRare",
    "Сфера возвышения": "Metadata/Items/Currency/CurrencyAddModToRare",
    "Большая сфера возвышения": "Metadata/Items/Currency/CurrencyAddModToRare2",
    "Совершенная сфера возвышения": "Metadata/Items/Currency/CurrencyAddModToRare3",
}

OMEN_IDS = {
    "Omen of Sinistral Exaltation": "Metadata/Items/Currency/OmenOnExaltAddPrefixes",
    "Omen of Dextral Exaltation": "Metadata/Items/Currency/OmenOnExaltAddSuffixes",
}


def action_ggg_ids(action_name):
    """Return the GGG currency/omen IDs required for a crafting action, or None if unmapped."""
    parts = action_name.split(" + ")
    base_id = CURRENCY_IDS.get(parts[0])
    if base_id is None:
        return None
    omen_ids = []
    for omen in parts[1:]:
        omen_id = OMEN_IDS.get(omen)
        if omen_id is None:
            return None
        omen_ids.append(omen_id)
    return [base_id, *omen_ids]


def ggg_prices_in_exalted(db, league, item_ids, now=None):
    """Query latest GGG prices in Exalted Orbs from the last 24 hours."""
    targets = set(item_ids)
    prices = {EXALTED_ORB: 1.0} if EXALTED_ORB in targets else {}
    if db is None or not league or not targets:
        return prices
    cutoff = (int(time.time()) if now is None else int(now)) - PRICE_HISTORY_HOURS * 3600
    rows = db.execute("""
        SELECT item, unit, raw FROM stats
        WHERE league = ? AND source = 'GGG' AND seen >= ?
          AND (item IN (?, ?) OR unit IN (?, ?))
        ORDER BY seen DESC
    """, (league, cutoff, EXALTED_ORB, DIVINE_ORB, EXALTED_ORB, DIVINE_ORB)).fetchall()
    direct_exalt = {}
    direct_divine = {}
    for row in rows:
        first, second, raw_text = row[0], row[1], row[2]
        if first == second:
            continue
        try:
            volumes = json.loads(raw_text)["volume_traded"]
        except (ValueError, TypeError, KeyError):
            continue
        first_vol, second_vol = volumes.get(first), volumes.get(second)
        if not first_vol or not second_vol:
            continue
        if EXALTED_ORB in (first, second):
            other = second if first == EXALTED_ORB else first
            if other not in direct_exalt:
                direct_exalt[other] = volumes[EXALTED_ORB] / volumes[other]
        if DIVINE_ORB in (first, second):
            other = second if first == DIVINE_ORB else first
            if other not in direct_divine:
                direct_divine[other] = volumes[DIVINE_ORB] / volumes[other]
    divine_in_exalt = direct_exalt.get(DIVINE_ORB)
    for item_id in targets:
        if item_id == EXALTED_ORB:
            prices[item_id] = 1.0
        elif item_id in direct_exalt:
            prices[item_id] = float(direct_exalt[item_id])
        elif divine_in_exalt is not None and item_id in direct_divine:
            prices[item_id] = float(direct_divine[item_id] * divine_in_exalt)
    return prices


def action_cost(action_name, prices):
    """Return total Exalted Orb cost for an action from GGG prices, or None if incomplete."""
    ids = action_ggg_ids(action_name)
    if not ids:
        return None
    component_prices = [prices.get(item_id) for item_id in ids]
    if any(price is None for price in component_prices):
        return None
    return sum(component_prices)


def target_chances(outcomes, missing):
    if not missing:
        return 0.0, 0.0
    if any(weight is None for _, _, weight in outcomes):
        return None, None
    total = sum(weight for _, _, weight in outcomes)
    if not total:
        return 0.0, 0.0
    any_tier = sum(weight for mod, _, weight in outcomes if mod_id(mod) in missing) / total
    return any_tier, top_tier_chance(outcomes, missing)


def recommend_action(actions, targets, t1_only):
    scored = [(action, target_chances(action[2], targets)[int(t1_only)]) for action in actions]
    return max(scored, key=lambda entry: (entry[1] or 0, " + " not in entry[0][0]))


def reachable_targets(outcomes, targets, t1_only):
    return {
        mod_id(mod) for mod, tiers, _ in outcomes
        if mod_id(mod) in targets and (not t1_only or any(tier["tier"] == 1 for tier in tiers))
    }


def step_value(chance, current, on_hit, on_miss, cost):
    """Expected net gain compared with selling the current item."""
    return chance * on_hit + (1 - chance) * on_miss - current - cost
