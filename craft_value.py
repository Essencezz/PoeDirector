from dataclasses import dataclass

from craft_simulator import mod_id, top_tier_chance


RESISTS = ("fire resistance", "cold resistance", "lightning resistance",
           "chaos resistance", "all elemental resistances")
ATTRIBUTES = ("to strength", "to dexterity", "to intelligence", "to all attributes")
ES = ("increased energy shield", "to maximum energy shield", "increased armour and energy shield")


@dataclass(frozen=True)
class BuildReference:
    name: str
    url: str
    slots: dict[str, tuple[str, ...]]


# Affix families recommended for rare gear in public endgame guides for 0.5.5.
REFERENCES = (
    BuildReference("Plants CoC · Scorpius",
                   "https://mobalytics.gg/poe-2/profile/scorpius/builds/scorps-plants-coc-endgame-guide", {
                       "Ring": ("maximum mana", "cast speed", "maximum life", "rarity of items", *RESISTS),
                       "Gloves": ("cast speed", "rarity of items", *RESISTS),
                       "Amulet": ("level of all spell skills", "to spirit", "critical hit chance",
                                  "critical damage bonus", "increased spell damage", "maximum energy shield",
                                  "rarity of items", *RESISTS),
                   }),
    BuildReference("Crit Blood Mage · Anthony",
                   "https://mobalytics.gg/poe-2/builds/anthonys-vampire-queen", {
                       "Ring": ("critical hit chance for spells", "critical spell damage bonus", "cast speed",
                                "increased spell damage", "maximum life", "rarity of items", "increased cold damage",
                                *RESISTS, *ATTRIBUTES),
                       "Body Armour": (*ES, *RESISTS),
                       "Helmet": (*ES, "maximum life", "critical hit chance", *RESISTS, *ATTRIBUTES),
                       "Gloves": (*ES, "maximum life", "critical damage bonus", "critical hit chance",
                                  "projectile damage", "projectile speed", "level of all projectile skills", *RESISTS),
                       "Boots": (*ES, "maximum life", "movement speed", *RESISTS),
                       "Amulet": ("increased spell damage", "to spirit", "maximum life", "maximum energy shield",
                                  "global defences", "critical hit chance", "level of all spell skills",
                                  "cast speed", "critical damage bonus", *RESISTS),
                       "Staff": ("increased spell damage", "as extra lightning damage", "as extra fire damage",
                                 "as extra cold damage", "critical hit chance for spells", "level of all spell skills",
                                 "cast speed", "critical spell damage bonus"),
                       "Wand": ("increased spell damage", "as extra lightning damage", "as extra fire damage",
                                "as extra cold damage", "critical hit chance for spells", "level of all spell skills",
                                "cast speed", "critical spell damage bonus"),
                   }),
    BuildReference("Crit Frostwolf · MrRonit",
                   "https://mobalytics.gg/poe-2/builds/crit-frostwolf-lvl-1-to-endgame", {
                       "Ring": ("physical damage to attacks", "cold damage to attacks", "leech",
                                "rarity of items", *RESISTS, *ATTRIBUTES),
                       "Amulet": ("level of all melee skills", "global defences", "to spirit", *ATTRIBUTES),
                       "Body Armour": ("maximum life", "to spirit", *RESISTS),
                   }),
)


def build_targets(reference, item_class, pool):
    phrases = reference.slots.get(item_class, ())
    return {mod_id(mod) for mod in pool if any(phrase in mod["name"].casefold() for phrase in phrases)}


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


def matching_references(item_class, pool, current_mods, actions, t1_only, references=REFERENCES):
    current = set(current_mods)
    candidates = []
    for reference in references:
        targets = build_targets(reference, item_class, pool)
        if targets:
            missing = targets - current
            _, chance = recommend_action(actions, missing, t1_only)
            candidates.append((reference, len(targets & current), chance or 0))
    candidates.sort(key=lambda entry: (entry[1], entry[2]), reverse=True)
    return [reference for reference, _, _ in candidates]


def reachable_targets(outcomes, targets, t1_only):
    return {
        mod_id(mod) for mod, tiers, _ in outcomes
        if mod_id(mod) in targets and (not t1_only or any(tier["tier"] == 1 for tier in tiers))
    }


def step_value(chance, current, on_hit, on_miss, cost):
    """Expected net gain compared with selling the current item."""
    return chance * on_hit + (1 - chance) * on_miss - current - cost
