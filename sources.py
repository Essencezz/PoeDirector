import json
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

GGG = "https://web.poecdn.com/api/currency-exchange/poe2"
NINJA = "https://poe.ninja/poe2/api/economy"

_USE_UTC = False


def set_use_utc(enabled: bool):
    global _USE_UTC
    _USE_UTC = bool(enabled)


def use_utc() -> bool:
    return _USE_UTC


def stamp(epoch):
    if use_utc():
        return datetime.fromtimestamp(epoch, timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    return datetime.fromtimestamp(epoch).astimezone().strftime("%Y-%m-%d %H:%M:%S")

class FetchCooldown(ValueError):
    def __init__(self, host, until):
        self.until = until
        super().__init__(f"Следующий запрос к {host} после {stamp(until)}.")


def fetch(db, url, contact, interval):
    now = int(time.time())
    host = url.split("/")[2]
    cached = db.execute("SELECT body, etag, received, until FROM cache WHERE url=?", (url,)).fetchone()
    if cached and cached[0] and now < cached[3]:
        return json.loads(cached[0]), cached[2]
    headers = {"User-Agent": f"PoE2-Market-Scanner/1.0 (contact: {contact})" if contact else "PoE2-Market-Scanner/1.0", "Accept": "application/json"}
    if cached and cached[1]:
        headers["If-None-Match"] = cached[1]
    with db:
        claimed = db.execute(
            """INSERT INTO cooldown VALUES (?, ?)
               ON CONFLICT(host) DO UPDATE SET until=excluded.until
               WHERE cooldown.until<=?""",
            (host, now + 5, now),
        ).rowcount
        if not claimed:
            until = db.execute("SELECT until FROM cooldown WHERE host=?", (host,)).fetchone()[0]
            raise FetchCooldown(host, until)
    try:
        with urlopen(Request(url, headers=headers), timeout=12) as response:
            data = json.load(response)
            received = now
            etag = response.headers.get("ETag")
            cache_control = response.headers.get("Cache-Control", "")
    except HTTPError as exc:
        if exc.code == 304 and cached and cached[0]:
            data, etag, received = json.loads(cached[0]), cached[1], cached[2]
            cache_control = exc.headers.get("Cache-Control", "")
        else:
            delay = 300 if exc.code != 429 else 3600
            retry = exc.headers.get("Retry-After")
            if retry:
                try:
                    delay = max(delay, int(retry))
                except ValueError:
                    try:
                        delay = max(delay, int(parsedate_to_datetime(retry).timestamp()) - now)
                    except (TypeError, ValueError, OverflowError):
                        pass
            db.execute("INSERT OR REPLACE INTO cooldown VALUES (?, ?)", (host, now + delay))
            db.commit()
            raise ValueError(f"{host}: HTTP {exc.code}. Повтор после {stamp(now + delay)}.") from exc
    except (URLError, OSError, ValueError) as exc:
        raise ValueError(f"{host}: {exc}") from exc
    max_age = re.search(r"\bmax-age=(\d+)", cache_control)
    until = now + max(interval, int(max_age[1]) if max_age else 0)
    db.execute("INSERT OR REPLACE INTO cache VALUES (?, ?, ?, ?, ?)",
               (url, json.dumps(data), etag, received, until))
    db.commit()
    return data, received

def ninja_leagues(db, contact):
    data, _ = fetch(db, NINJA + "/leagues", contact, 900)
    if not isinstance(data, list):
        raise ValueError("Неожиданный формат списка лиг poe.ninja.")
    return [(row["id"], row["name"]) for row in data]

def ggg_hour(db, contact, cursor, interval=3600):
    url = f"{GGG}/{cursor}" if cursor else GGG
    data, received_at = fetch(db, url, contact, interval)
    following = int(data["next_change_id"])
    if cursor == following and not data["markets"]:
        with db:
            db.execute("UPDATE cache SET until=MIN(until, ?) WHERE url=?",
                       (received_at + min(interval, 300), url))
        return following, 0
    hour = cursor or following - 3600
    rows = []
    for market in data["markets"]:
        a, b = market["market_pair"]
        volumes = market["volume_traded"]
        volume = volumes.get(a)
        other = volumes.get(b)
        rate = other / volume if other is not None and volume else None
        rows.append((market["league"], "GGG", hour, "Часовой дайджест", a, b,
                     a, rate, volume, json.dumps(market)))
    save_stats(db, rows)
    if cursor:
        with db:
            db.execute("UPDATE cache SET until=MAX(until, ?) WHERE url=?",
                       (int(time.time()) + 3 * 3600, url))
    return following, len(rows)

def save_stats(db, rows):
    with db:
        db.executemany("INSERT OR REPLACE INTO stats VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)

