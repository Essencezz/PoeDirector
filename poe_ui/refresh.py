from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import sqlite3
import time
import streamlit as st
from storage import connect
from sources import GGG, ggg_hour


def check_hour(db, league, contact, hour, interval):
    try:
        ggg_hour(db, contact, hour, interval=interval)
    finally:
        with db:
            db.execute("INSERT OR REPLACE INTO ggg_checks VALUES (?, ?)", (league, int(time.time())))


def latest_snapshot(db, league):
    return db.execute("SELECT MAX(seen) FROM stats WHERE league=? AND source='GGG'",
                      (league,)).fetchone()[0]


def check_latest(db, league):
    now = int(time.time())
    hour = now // 3600 * 3600 - 3600
    before = latest_snapshot(db, league)
    check_hour(db, league, "", hour, 300)
    after = latest_snapshot(db, league)
    return after is not None and (before is None or after > before)


def fetch_ggg_hours(db, league, contact, now, boundary, hours, *, history_hours):
    cutoff = boundary - history_hours * 3600
    saved = {row[0] for row in db.execute(
        "SELECT DISTINCT seen FROM stats WHERE source='GGG' AND league=? AND seen>=? AND seen<?",
        (league, cutoff, boundary),
    )}
    pending = [*hours, *(hour for hour in range(hours[-1] - 3600, cutoff - 1, -3600)
                          if hour not in saved)]
    cached_urls = {row["url"] for row in db.execute(
        "SELECT url FROM cache WHERE url LIKE ? AND until>?", (f"{GGG}/%", now)
    )}
    for hour in pending:
        if f"{GGG}/{hour}" in cached_urls:
            continue
        cooldown = db.execute("SELECT until FROM cooldown WHERE host='web.poecdn.com'").fetchone()
        if cooldown and cooldown[0] > now:
            break
        try:
            check_hour(db, league, contact, hour, interval=300 if hour == hours[0] else 3600)
            return True, None
        except (ValueError, KeyError, TypeError) as exc:
            with db:
                db.execute(
                    "UPDATE cooldown SET until=MAX(until, ?) WHERE host='web.poecdn.com'",
                    (now + 300,),
                )
            return True, str(exc)
    return False, None


@st.cache_resource
def market_executor():
    return ThreadPoolExecutor(max_workers=1, thread_name_prefix="market-history")


def update_history(league, contact, boundary, history_hours):
    with closing(connect()) as db:
        now = int(time.time())
        hours = [boundary - offset * 3600 for offset in range(1, 4)]
        return fetch_ggg_hours(db, league, contact, now, boundary, hours,
                               history_hours=history_hours)


def history_revision(db, league, boundary, hours):
    return tuple(db.execute(
        """SELECT COUNT(*), MAX(rowid) FROM stats
           WHERE league=? AND source='GGG' AND seen>=? AND seen<?""",
        (league, boundary - hours * 3600, boundary),
    ).fetchone())


@st.fragment(run_every=15)
def poll_history(league, contact, boundary, history_hours, revision):
    future = st.session_state.get("market_refresh_future")
    if future is not None and future.done():
        st.session_state.pop("market_refresh_future")
        try:
            checked, error = future.result()
        except sqlite3.OperationalError as exc:
            checked, error = True, str(exc)
        if checked:
            previous_error = st.session_state.get("ggg_flip_error")
            st.session_state["ggg_flip_error"] = error
            if previous_error != error:
                st.rerun()
        future = None
    if future is None:
        st.session_state["market_refresh_future"] = market_executor().submit(
            update_history, league, contact, boundary, history_hours
        )
    with closing(connect()) as db:
        latest_revision = history_revision(db, league, boundary, history_hours)
    if latest_revision != revision or int(time.time()) // 3600 * 3600 != boundary:
        st.rerun()
