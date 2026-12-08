from craft_simulator import mod_id, top_tier_chance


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
