import json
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


def positive(value):
    try:
        number = Fraction(str(value))
    except (ValueError, ZeroDivisionError, TypeError):
        return None
    return number if number > 0 else None


def latest_overviews(db, league, cutoff):
    return db.execute("""
        SELECT s.* FROM stats AS s
        JOIN (SELECT category, MAX(seen) AS seen FROM stats
              WHERE league=? AND source='poe.ninja' AND seen>=? GROUP BY category) latest
        USING (category, seen)
        WHERE s.league=? AND s.source='poe.ninja'
        ORDER BY s.seen DESC, s.category, s.item
    """, (league, cutoff, league)).fetchall()


def market_rates(db, league, cutoff):
    rows = latest_overviews(db, league, cutoff)
    prices, names, paired = {}, {}, []
    categories = set()
    for row in rows:
        item, unit, seen = row["item"], row["unit"], row["seen"]
        categories.add(row["category"])
        names.setdefault(item, row["name"])
        names.setdefault(unit, unit)
        price = positive(row["price"])
        if price:
            prices.setdefault((item, unit), (price, seen))
        line = json.loads(row["raw"])
        counter = line.get("maxVolumeCurrency")
        rate = positive(line.get("maxVolumeRate"))
        if isinstance(counter, str) and counter and counter != item and rate:
            paired.append((item, counter, unit, rate, seen))

    edges = {}
    def add(a, b, rate, seen, basis, replace=False):
        if a != b and (replace or (a, b) not in edges):
            edges[a, b] = Rate(a, b, rate, seen, basis)
            edges[b, a] = Rate(b, a, 1 / rate, seen, basis)

    for (item, unit), (price, seen) in prices.items():
        add(item, unit, price, seen, "Цена в базовой валюте")

    direct = inverse = 0
    anchors = []
    for item, counter, unit, rate, seen in paired:
        # A pair against the reference currency supplies an anchor for the rate units.
        # Cross-pair deviations must not decide how to interpret their own direction.
        if counter == unit and (item, unit) in prices:
            anchors.append((rate, prices[item, unit][0]))
        elif item == unit and (counter, unit) in prices:
            anchors.append((rate, 1 / prices[counter, unit][0]))
    for rate, expected in anchors:
        normal_error = max(rate / expected, expected / rate)
        inverse_error = max(rate * expected, 1 / (rate * expected))
        if normal_error < inverse_error and normal_error <= Fraction(3, 2):
            direct += 1
        elif inverse_error < normal_error and inverse_error <= Fraction(3, 2):
            inverse += 1

    used = set()
    for item, counter, unit, rate, seen in paired:
        key = frozenset((item, counter))
        if key in used or (direct == inverse and rate != 1):
            continue
        if (item, counter) in edges and edges[item, counter].seen > seen:
            continue
        add(item, counter, rate if direct >= inverse else 1 / rate,
            seen, "Курс пары с наибольшим оборотом", replace=True)
        used.add(key)
    return list(edges.values()), names, categories


def best_amount(route, maximum_output, capital, by_margin):
    """Choose integer input for a fixed route, keeping unused capital in reserve."""
    def cost(output, legs=route):
        for edge in reversed(legs):
            num, den = edge.rate.numerator, edge.rate.denominator
            output = (output * den + num - 1) // num
        return output

    def score(received, spent):
        profit = received - spent
        margin = Fraction(profit, spent)
        return (margin, profit, -spent) if by_margin else (profit, margin, -spent)

    if any(edge.max_input is not None for edge in route):
        affordable = capital
        for index, edge in enumerate(route):
            if edge.max_input is not None:
                affordable = min(affordable, cost(edge.max_input + 1, route[:index]) - 1)
        available = affordable
        for edge in route:
            available = available * edge.rate.numerator // edge.rate.denominator
        maximum_output = min(maximum_output, available)

    best = None
    intervals = [(1, maximum_output)] if maximum_output > 0 else []
    while intervals:
        low, high = intervals.pop()
        minimum_spend = cost(low)
        optimistic_profit = high - minimum_spend
        if optimistic_profit <= 0 or (best and score(high, minimum_spend) <= best[0]):
            continue
        spent = cost(high)
        if high > spent:
            candidate = score(high, spent)
            if best is None or candidate > best[0]:
                best = (candidate, spent)
        if low < high:
            middle = (low + high) // 2
            intervals.append((low, middle))
            if middle + 1 < high:
                intervals.append((middle + 1, high - 1))

    if best is None:
        return None
    _, spent = best
    amount, steps = spent, []
    for edge in route:
        received = amount * edge.rate.numerator // edge.rate.denominator
        steps.append((edge, amount, received))
        amount = received
    return capital - spent + amount, spent, steps


def ranked_routes(edges, base, capital, max_steps, limit=15, by_margin=False):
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

    def ranking(result):
        final, spent, steps = result
        profit = final - capital
        margin = Fraction(profit, spent)
        return (-margin, -profit, len(steps)) if by_margin else (-profit, -margin, len(steps))

    def walk(currency, balance, visited, route, rate):
        remaining = max_steps - len(route) - 1
        for bound, edge in outgoing(currency, remaining):
            possible = rate * bound
            if possible <= 1:
                break
            if len(best) == limit:
                worst_final, worst_spent, _ = best[-1]
                worst_profit = worst_final - capital
                if by_margin:
                    if possible < 1 + Fraction(worst_profit, worst_spent):
                        break
                elif min(capital * (possible - 1), balance * bound - 1) < worst_profit:
                    break
            if distance.get(edge.get, max_steps) > remaining:
                continue
            if edge.get in visited and edge.get != base:
                continue
            available = min(balance, edge.max_input) if edge.max_input is not None else balance
            received = available * edge.rate.numerator // edge.rate.denominator
            if received <= 0:
                continue
            ratio = rate * edge.rate
            if edge.get == base:
                if ratio > 1:
                    candidate = best_amount(route + [edge], received, capital, by_margin)
                    if candidate:
                        best.append(candidate)
                        best.sort(key=ranking)
                        del best[limit:]
            else:
                walk(edge.get, received, visited | {edge.get}, route + [edge], ratio)

    walk(base, capital, {base}, [], Fraction(1))
    return best


def flip_targets(rows, edges, base, capital, margin, limit=10):
    """Rank affordable entry-price targets using comparable traded turnover."""
    rates = {(edge.give, edge.get): edge.rate for edge in edges}
    factor = 1 + Fraction(str(margin)) / 100
    targets = {}
    for row in rows:
        item, unit = row["item"], row["unit"]
        if item == base:
            continue
        conversion = Fraction(1) if unit == base else rates.get((unit, base))
        price, volume = positive(row["price"]), positive(row["volume"])
        if not conversion or not price or not volume:
            continue
        exit_price = rates.get((item, base), price * conversion)
        entry_limit = exit_price / factor
        quantity = int(capital // entry_limit)
        if not quantity:
            continue
        proceeds = int(quantity * exit_price)
        spending_limit = min(capital, int(proceeds / factor))
        if not spending_limit or proceeds <= spending_limit:
            continue
        target = dict(item=item, name=row["name"], category=row["category"], seen=row["seen"],
                      turnover=volume * conversion, exit_price=exit_price, count=quantity,
                      spend=spending_limit, profit=proceeds-spending_limit)
        old = targets.get(item)
        if old is None or (target["seen"], target["turnover"]) > (old["seen"], old["turnover"]):
            targets[item] = target
    return sorted(targets.values(), key=lambda row: (-row["turnover"], -row["profit"], row["name"]))[:limit]


def alternative_exit(edges, item, base, quantity, max_steps):
    """Find the best return path with at least one intermediate currency."""
    graph, reverse = defaultdict(list), defaultdict(list)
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
    best = None

    def walk(currency, amount, visited, steps):
        nonlocal best
        for edge in graph[currency]:
            if distance.get(edge.get, max_steps) + len(steps) + 1 > max_steps:
                continue
            received = amount * edge.rate.numerator // edge.rate.denominator
            if received <= 0 or edge.get in visited:
                continue
            candidate = steps + [(edge, amount, received)]
            if edge.get == base:
                if steps and (best is None or (received, -len(candidate)) > (best[0], -len(best[1]))):
                    best = received, candidate
            else:
                walk(edge.get, received, visited | {edge.get}, candidate)

    walk(item, quantity, {item}, [])
    return best
