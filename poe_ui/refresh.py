import streamlit as st
from sources import GGG, ggg_hour
from ggg_flips import PRICE_HISTORY_HOURS


def refresh_ggg_hours(db, league, contact, now, boundary, hours):
    cutoff = boundary - PRICE_HISTORY_HOURS * 3600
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
            ggg_hour(db, contact, hour, interval=300 if hour == hours[0] else 3600)
            st.session_state.pop("ggg_flip_error", None)
        except (ValueError, KeyError, TypeError) as exc:
            st.session_state["ggg_flip_error"] = str(exc)
            with db:
                db.execute(
                    "UPDATE cooldown SET until=MAX(until, ?) WHERE host='web.poecdn.com'",
                    (now + 300,),
                )
        break
