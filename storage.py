import os
import sqlite3
from pathlib import Path


def default_database():
    project_db = Path(__file__).with_name("market.sqlite3")
    if os.name == "nt" and project_db.resolve().drive.startswith("\\\\"):
        local_db = Path(os.environ["LOCALAPPDATA"]) / "PoeDirector" / project_db.name
        # Preserve existing project data on installations that already used it.
        if not local_db.exists() and project_db.exists() and project_db.stat().st_size:
            return project_db
        local_db.parent.mkdir(parents=True, exist_ok=True)
        return local_db
    return project_db


def connect(path=None):
    db = sqlite3.connect(path if path is not None else default_database())
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS preferences (name TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS ggg_checks (league TEXT PRIMARY KEY, checked INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS quotes (
          id INTEGER PRIMARY KEY, league TEXT, give TEXT, get TEXT,
          pay INTEGER, receive INTEGER, lots INTEGER, gold INTEGER, seen INTEGER
        );
        CREATE INDEX IF NOT EXISTS quote_league ON quotes(league, give, get, seen);
        CREATE TABLE IF NOT EXISTS stats (
          league TEXT, source TEXT, seen INTEGER, category TEXT, item TEXT,
          unit TEXT, name TEXT, price REAL, volume REAL, raw TEXT,
          PRIMARY KEY (league, source, seen, category, item, unit)
        );
        CREATE INDEX IF NOT EXISTS stats_league_source_hour ON stats(league, source, seen);
        CREATE TABLE IF NOT EXISTS cache (
          url TEXT PRIMARY KEY, body TEXT, etag TEXT, received INTEGER, until INTEGER
        );
        CREATE TABLE IF NOT EXISTS cooldown (host TEXT PRIMARY KEY, until INTEGER);
        CREATE TABLE IF NOT EXISTS leagues (id TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE IF NOT EXISTS craft_guide_sets (
          league TEXT NOT NULL, patch TEXT NOT NULL, updated INTEGER NOT NULL, guides TEXT NOT NULL,
          PRIMARY KEY (league, patch)
        );
        CREATE TABLE IF NOT EXISTS craft_ninja_builds (
          league TEXT NOT NULL, url TEXT NOT NULL, class TEXT NOT NULL, build TEXT NOT NULL,
          PRIMARY KEY (league, url)
        );
        CREATE TABLE IF NOT EXISTS trade_search_filters (
          name TEXT PRIMARY KEY NOT NULL, url TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS rare_ring_prices (
          league TEXT, seen INTEGER, price REAL,
          PRIMARY KEY (league, seen)
        );
        CREATE TABLE IF NOT EXISTS rare_ring_listings (
          id INTEGER PRIMARY KEY, league TEXT NOT NULL, seen INTEGER NOT NULL, price REAL NOT NULL
        );
        CREATE INDEX IF NOT EXISTS rare_ring_listings_hour ON rare_ring_listings(league, seen);
        CREATE TABLE IF NOT EXISTS journal (
          id INTEGER PRIMARY KEY, league TEXT, currency TEXT, spent INTEGER,
          received INTEGER, minutes REAL, gold INTEGER, seen INTEGER, note TEXT
        );
    """)
    if "source" not in {row["name"] for row in db.execute("PRAGMA table_info(quotes)")}:
        try:
            db.execute("ALTER TABLE quotes ADD COLUMN source TEXT NOT NULL DEFAULT 'Ручной ввод'")
            db.commit()
        except sqlite3.OperationalError:
            if "source" not in {row["name"] for row in db.execute("PRAGMA table_info(quotes)")}:
                raise
    return db


def preference(db, name, default=""):
    row = db.execute("SELECT value FROM preferences WHERE name=?", (name,)).fetchone()
    return row[0] if row else default


def save_preference(db, name, value):
    if preference(db, name, None) != value:
        with db:
            db.execute("INSERT OR REPLACE INTO preferences VALUES (?, ?)", (name, value))
