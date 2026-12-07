from dataclasses import dataclass
from collections import defaultdict
from math import prod


@dataclass(frozen=True)
class Quote:
    give: str
    get: str
    pay: int
    receive: int
    lots: int
    gold: int
    seen: int
    source: str = "Ручной ввод"


def plan_route(route, capital, gold):
    """Find the best integer-lot result for a fixed route."""
    if prod(q.receive for q in route) <= prod(q.pay for q in route):
        return None
    last = route[-1]
    available = capital
    for quote in route:
        available = min(available // quote.pay, quote.lots) * quote.receive
    upper = available // last.receive

    def required(final_lots):
        balance = final_lots * last.receive
        gold_cost = 0
        steps = []
        for quote in reversed(route):
            lots = (balance + quote.receive - 1) // quote.receive
            if lots > quote.lots:
                return None
            gold_cost += lots * quote.gold
            balance = lots * quote.pay
            steps.append((quote, lots, balance, lots * quote.receive))
        if balance <= capital and gold_cost <= gold:
            return balance, gold_cost, list(reversed(steps))
        return None

    # Capital and gold requirements never decrease as the desired output grows.
    low, high = 0, upper
    while low < high:
        middle = (low + high + 1) // 2
        if required(middle):
            low = middle
        else:
            high = middle - 1

    best = None
    best_profit = 0
    intervals = [(1, low)] if low else []
    while intervals:
        left, right = intervals.pop()
        minimum_spend, _, _ = required(left)
        if right * last.receive - minimum_spend < best_profit:
            continue
        spent, gold_cost, steps = required(right)
        profit = right * last.receive - spent
        if profit > best_profit or (profit == best_profit and best and
                                    (gold_cost, spent) < (best[1], best[2][0][2])):
            best_profit = profit
            best = (profit, gold_cost, steps)
        if left < right:
            middle = (left + right) // 2
            intervals.append((left, middle))
            if middle + 1 < right:
                intervals.append((middle + 1, right - 1))

    return best


def scan(quotes, base, capital, gold, now, ttl, max_steps=5):
    """Evaluate closed simple routes using fresh directed observations."""
    if capital <= 0 or gold < 0 or ttl <= 0 or max_steps < 2:
        return []
    graph = defaultdict(list)
    for quote in quotes:
        if (0 <= now - quote.seen <= ttl and quote.give != quote.get
                and min(quote.pay, quote.receive, quote.lots) > 0 and quote.gold >= 0):
            graph[quote.give].append(quote)
    results = []

    def walk(currency, path, visited):
        for quote in graph[currency]:
            if quote.get == base:
                route = path + [quote]
                plan = plan_route(route, capital, gold)
                if plan is None:
                    continue
                profit, gold_cost, steps = plan
                age = max(now - step[0].seen for step in steps)
                bottleneck = max(steps, key=lambda step: step[1] / step[0].lots)
                usage = bottleneck[1] / bottleneck[0].lots
                results.append(dict(
                    steps=steps, profit=profit, roi=100 * profit / capital,
                    margin=100 * profit / steps[0][2], gold=gold_cost, age=age,
                    depth=1-usage, risk=age / ttl + usage + (len(steps)-2) / 4,
                    bottleneck=bottleneck[0],
                ))
            elif quote.get not in visited and len(path) + 1 < max_steps:
                walk(quote.get, path + [quote], visited | {quote.get})

    walk(base, [], {base})
    return results


def hourly(entries):
    """Completed routes in one denomination, with user-entered active minutes."""
    profit = sum(row[1] - row[0] for row in entries)
    minutes = sum(row[2] for row in entries)
    return profit, profit * 60 / minutes if minutes else None
