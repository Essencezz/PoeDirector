import csv
from datetime import datetime
from io import StringIO

FIELDS = ("give", "get", "pay", "receive", "lots", "gold", "seen_utc")
CSV_HEADER = ",".join(FIELDS) + "\n"

def parse_snapshot(content, now):
    reader = csv.DictReader(StringIO(content.decode("utf-8-sig"), newline=""))
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise ValueError(f"Ожидаемые столбцы: {', '.join(FIELDS)}")
    rows = []
    for row in reader:
        try:
            if None in row or any(value is None for value in row.values()):
                raise ValueError
            give, get = row["give"].strip(), row["get"].strip()
            pay, receive, lots, gold = (int(row[key]) for key in FIELDS[2:6])
            observed = datetime.fromisoformat(row["seen_utc"])
            if observed.tzinfo is None:
                raise ValueError
            seen = int(observed.timestamp())
            if not give or not get or give == get or min(pay, receive) < 1:
                raise ValueError
            if min(lots, gold) < 0 or seen > now or seen < 0:
                raise ValueError
            if max(pay, receive, lots, gold) >= 2**63:
                raise ValueError
        except (ValueError, OverflowError, OSError) as exc:
            raise ValueError(f"Проверьте значения в строке {reader.line_num}.") from exc
        rows.append((give, get, pay, receive, lots, gold, seen))
    if not rows:
        raise ValueError("CSV не содержит котировок.")
    return rows

def save_snapshot(db, league, rows, source):
    with db:
        db.executemany(
            "INSERT INTO quotes(league,give,get,pay,receive,lots,gold,seen,source) "
            "SELECT ?,?,?,?,?,?,?,?,? WHERE NOT EXISTS (SELECT 1 FROM quotes WHERE "
            "league=? AND give=? AND get=? AND pay=? AND receive=? AND lots=? AND gold=? AND seen=? AND source=?)",
            [(league, *row, source, league, *row, source) for row in rows],
        )

