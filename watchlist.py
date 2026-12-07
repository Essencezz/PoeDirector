def market_watch(db, league, source, category):
    """Compare the two latest observations per market and denomination."""
    rows = db.execute("""
        WITH ranked AS (
            SELECT *, ROW_NUMBER() OVER (
                PARTITION BY item, unit ORDER BY seen DESC
            ) AS position
            FROM stats
            WHERE league=? AND source=? AND category=? AND price IS NOT NULL
        )
        SELECT current.item, current.name, current.unit, current.price,
               current.volume, current.seen, previous.price AS previous_price,
               previous.seen AS previous_seen
        FROM ranked AS current
        LEFT JOIN ranked AS previous
          ON previous.item=current.item AND previous.unit=current.unit
          AND previous.position=2
        WHERE current.position=1
    """, (league, source, category))
    markets = []
    for row in rows:
        result = dict(row)
        before = result["previous_price"]
        result["change"] = 100 * (result["price"] - before) / before if before and before > 0 else None
        markets.append(result)
    return markets

