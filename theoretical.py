from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache


@dataclass(frozen=True)
class Rate:
    give: str
    get: str
    rate: Fraction
    seen: int
    basis: str
    max_input: int | None = None
    hourly_volume: int | None = None
    price_change: Fraction | None = None


RISK_WEIGHTS = (Fraction(1), Fraction(7, 10), Fraction(4, 10), Fraction(15, 100))


def route_risk_level(steps):
    spent = steps[0][1]
    margin = Fraction(steps[-1][2] - spent, spent)
    margin_risk = sum(margin <= limit for limit in (Fraction(1, 10), Fraction(1, 20), Fraction(3, 100)))
    market_risk = max(
        2 if edge.price_change is None else sum(
            abs(edge.price_change) > limit for limit in (Fraction(1, 20), Fraction(1, 10), Fraction(1, 5))
        )
        for edge, _, _ in steps
    )
    return max(margin_risk, market_risk)


def replay_route(path, amount, rates, *, gold_budget=None, gold_fees=None):
    steps = []
    gold = 0
    for leg in path:
        edge = rates.get((leg.give, leg.get))
        if edge is None:
            return steps, "missing"
        if edge.max_input is not None and amount > edge.max_input:
            return steps, "volume"
        received = amount * edge.rate.numerator // edge.rate.denominator
        if received <= 0:
            return steps, "zero"
        gold += received * (gold_fees or {}).get(edge.get, 0)
        if gold_budget is not None and gold > gold_budget:
            return steps, "gold"
        steps.append((edge, amount, received))
        amount = received
    return steps, None


def route_stability(path, spent, history, *, gold_budget=None, gold_fees=None):
    profitable = checked = 0
    for rates in history.values():
        if any((edge.give, edge.get) not in rates for edge in path):
            continue
        checked += 1
        steps, failure = replay_route(path, spent, rates, gold_budget=gold_budget, gold_fees=gold_fees)
        if failure is None and steps[-1][2] > spent:
            profitable += 1
    return profitable, checked


def break_even_step(steps):
    needed = steps[0][1]
    candidates = []
    for index in reversed(range(len(steps))):
        edge, paid, received = steps[index]
        candidates.append((Fraction(needed, received), index, paid, needed))
        needed = (needed * edge.rate.denominator + edge.rate.numerator - 1) // edge.rate.numerator
    _, index, paid, needed = max(candidates)
    return index, paid, needed


def step_gold_costs(steps, gold_fees):
    return [
        gold_fees[edge.get] * received if edge.get in gold_fees else None
        for edge, _, received in steps
    ]


def ranked_routes(edges, base, capital, max_steps, limit=15, by_margin=False, *, gold_budget=None, gold_fees=None, capital_variation=0, optimal=False, history=None, by_gold=False):
    gold_fees = gold_fees or {}
    minimum = (capital * (100 - capital_variation) + 99) // 100
    maximum = capital * (100 + capital_variation) // 100
    graph = defaultdict(list)
    reverse = defaultdict(list)
    for edge in edges:
        graph[edge.give].append(edge)
        reverse[edge.get].append(edge.give)
    distance, frontier = {base: 0}, [base]
    for depth in range(1, max_steps):
        following = []
        for currency in frontier:
            for previous in reverse[currency]:
                if previous not in distance:
                    distance[previous] = depth
                    following.append(previous)
        frontier = following
    best = []
    # Allow revisits in these bounds. This can only overestimate a simple route's return.
    return_bounds = [{base: Fraction(1)}]
    for _ in range(max_steps - 1):
        previous = return_bounds[-1]
        current = {base: Fraction(1)}
        for outgoing_edges in graph.values():
            for edge in outgoing_edges:
                if edge.get in previous and edge.give != base:
                    value = edge.rate * previous[edge.get]
                    if value > current.get(edge.give, 0):
                        current[edge.give] = value
        return_bounds.append(current)

    @lru_cache(maxsize=None)
    def outgoing(currency, remaining):
        bounds = return_bounds[remaining]
        options = [(edge.rate * bounds[edge.get], edge) for edge in graph[currency] if edge.get in bounds]
        return sorted(options, key=lambda option: option[0], reverse=True)

    @lru_cache(maxsize=16384)
    def stability_weight(path, spent):
        if not history:
            return Fraction(1)
        profitable, _ = route_stability(path, spent, history, gold_budget=gold_budget, gold_fees=gold_fees)
        return Fraction(1 + profitable, 1 + len(history))

    def ranking(result):
        final, spent, steps = result
        profit = final - spent
        margin = Fraction(profit, spent)
        if by_gold:
            costs = step_gold_costs(steps, gold_fees)
            if all(cost is not None for cost in costs) and (gold := sum(costs)) > 0:
                return (0, -Fraction(profit, gold), -profit, len(steps))
            return (1, -profit, -margin, len(steps))
        if optimal:
            risk = route_risk_level(steps)
            stability = stability_weight(tuple(edge for edge, _, _ in steps), spent)
            return (-profit * RISK_WEIGHTS[risk] * stability, risk, -profit, len(steps))
        return (-margin, -profit, len(steps)) if by_margin else (-profit, -margin, len(steps))

    def quote(route, amount):
        steps = []
        gold = 0
        for edge in route:
            if edge.max_input is not None and amount > edge.max_input:
                return None
            received = amount * edge.rate.numerator // edge.rate.denominator
            gold += received * gold_fees.get(edge.get, 0)
            if gold_budget is not None and gold > gold_budget:
                return None
            steps.append((edge, amount, received))
            amount = received
        return amount, steps

    def best_quote(route, upper, rate):
        chosen = None
        intervals = [(minimum, upper)]
        while intervals:
            low, high = intervals.pop()
            final, steps = quote(route, high)
            if final > high:
                candidate = (final, high, steps)
                if chosen is None or ranking(candidate) < ranking(chosen):
                    chosen = candidate
            if low == high:
                continue
            remaining_high = high - 1
            profit_bound = min(final - low, remaining_high * (rate - 1))
            margin_bound = min(Fraction(final - low, low), rate - 1)
            if profit_bound <= 0:
                continue
            optimistic = (-margin_bound, -profit_bound) if by_margin else (-profit_bound, -margin_bound)
            if chosen is not None:
                chosen_rank = ranking(chosen)
                if by_gold:
                    if chosen_rank[0] == 0:
                        _, low_steps = quote(route, low)
                        min_gold = max(1, sum(step_gold_costs(low_steps, gold_fees)))
                        if profit_bound / min_gold < -chosen_rank[1]:
                            continue
                    elif profit_bound < -chosen_rank[1]:
                        continue
                elif optimal:
                    if profit_bound < -chosen_rank[0]:
                        continue
                elif optimistic >= chosen_rank[:2]:
                    continue
            middle = (low + remaining_high) // 2
            intervals.append((low, middle))
            if middle < remaining_high:
                intervals.append((middle + 1, remaining_high))
        return chosen

    def walk(currency, balance, visited, route, rate, upper):
        remaining = max_steps - len(route) - 1
        for bound, edge in outgoing(currency, remaining):
            possible = rate * bound
            if possible <= 1:
                break
            if len(best) == limit:
                worst_final, worst_spent, _ = best[-1]
                worst_profit = worst_final - worst_spent
                if by_gold:
                    worst_rank = ranking(best[-1])
                    if worst_rank[0] == 0:
                        # The last exchange receives at least minimum + 1 on every profitable route.
                        min_gold = max(1, (minimum + 1) * gold_fees.get(base, 0))
                        if min(upper * (possible - 1), balance * bound - minimum) / min_gold < -worst_rank[1]:
                            break
                elif optimal:
                    if min(upper * (possible - 1), balance * bound - minimum) < -ranking(best[-1])[0]:
                        break
                elif by_margin:
                    if possible < 1 + Fraction(worst_profit, worst_spent):
                        break
                elif min(upper * (possible - 1), balance * bound - minimum) < worst_profit:
                    break
            if distance.get(edge.get, max_steps) > remaining:
                continue
            if edge.get in visited and edge.get != base:
                continue
            next_route = route + [edge]
            next_upper = upper
            result = quote(next_route, upper)
            if result is None:
                low, high = minimum, upper - 1
                while low <= high:
                    middle = (low + high) // 2
                    if quote(next_route, middle) is None:
                        high = middle - 1
                    else:
                        low = middle + 1
                if high < minimum:
                    continue
                next_upper = high
                result = quote(next_route, next_upper)
            received, _ = result
            if received <= 0:
                continue
            ratio = rate * edge.rate
            if edge.get == base:
                candidate = best_quote(next_route, next_upper, ratio)
                if candidate:
                    best.append(candidate)
                    best.sort(key=ranking)
                    del best[limit:]
            else:
                walk(edge.get, received, visited | {edge.get}, next_route, ratio, next_upper)

    walk(base, maximum, {base}, [], Fraction(1), maximum)
    return best
