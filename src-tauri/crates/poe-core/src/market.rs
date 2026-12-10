use std::collections::{BTreeMap, HashMap};

use num_traits::ToPrimitive;
use rusqlite::{params, Connection};
use serde::Serialize;

use crate::currency::{currency_icon, currency_name, DIVINE_ORB, EXALTED_ORB};
use crate::error::CoreError;
use crate::flips::{historical_rates, MarketRow};
use crate::sources::latest_snapshot;
use crate::storage::get_preference;

#[derive(Serialize)]
pub struct MarketCurrency {
    pub id: String,
    pub name: String,
    pub icon: Option<String>,
    pub points: Vec<(i64, f64)>,
}

#[derive(Serialize)]
pub struct MarketHistory {
    pub currencies: Vec<MarketCurrency>,
    pub favorites: Vec<String>,
    pub archive_end: Option<i64>,
}

pub fn market_history(
    conn: &Connection,
    league: &str,
    hours: i64,
    archived: bool,
) -> Result<MarketHistory, CoreError> {
    let archive_end = if archived {
        latest_snapshot(conn, league)?.map(|hour| (hour.div_euclid(3600) + 1) * 3600)
    } else {
        None
    };
    let boundary = archive_end.unwrap_or_else(|| chrono::Utc::now().timestamp().div_euclid(3600) * 3600);
    let cutoff = boundary - (hours.clamp(1, 168) + 1) * 3600;
    let mut stmt = conn.prepare(
        "SELECT item, unit, seen, raw FROM stats
         WHERE league = ?1 AND source = 'GGG' AND seen >= ?2 AND seen < ?3
         ORDER BY seen, item, unit",
    )?;
    let markets = stmt
        .query_map(params![league, cutoff, boundary], |row| {
            Ok(MarketRow {
                item: row.get(0)?,
                unit: row.get(1)?,
                seen: row.get(2)?,
                raw: row.get(3)?,
            })
        })?
        .collect::<Result<Vec<_>, _>>()?;

    let mut hourly = BTreeMap::<_, Vec<_>>::new();
    for rate in historical_rates(&markets) {
        hourly.entry(rate.seen).or_default().push(rate);
    }
    let mut history = BTreeMap::<String, Vec<(i64, f64)>>::new();
    let mut turnover = HashMap::<String, f64>::new();
    for (hour, rates) in hourly {
        let pairs: BTreeMap<_, _> = rates
            .iter()
            .map(|rate| ((rate.give.as_str(), rate.get.as_str()), rate))
            .collect();
        let mut quotes = HashMap::from([(DIVINE_ORB, 1.0)]);
        for ((item, unit), rate) in &pairs {
            let points = history.entry((*item).to_owned()).or_default();
            if let Some(price) = rate.rate.to_f64() {
                if *unit == DIVINE_ORB {
                    quotes.insert(item, price);
                    points.push((hour, price));
                } else if *item == DIVINE_ORB && *unit == EXALTED_ORB {
                    points.push((hour, price));
                }
            }
        }
        for ((item, unit), rate) in &pairs {
            if item >= unit {
                continue;
            }
            let volume = if let Some(price) = quotes.get(item) {
                price * rate.max_input.unwrap_or_default() as f64
            } else if let (Some(price), Some(inverse)) =
                (quotes.get(unit), pairs.get(&(*unit, *item)))
            {
                price * inverse.max_input.unwrap_or_default() as f64
            } else {
                continue;
            };
            for currency in [item, unit] {
                *turnover.entry((*currency).to_owned()).or_default() += volume;
            }
        }
    }
    let mut currencies: Vec<_> = history
        .into_iter()
        .map(|(id, points)| MarketCurrency {
            name: currency_name(&id),
            icon: currency_icon(&id),
            id,
            points,
        })
        .collect();
    let volume = |id: &str| turnover.get(id).copied().unwrap_or_default();
    currencies.sort_by(|a, b| volume(&b.id).total_cmp(&volume(&a.id)));
    let raw = get_preference(conn, FAVORITES_KEY, "[]")?;
    let favorites = serde_json::from_str(&raw).unwrap_or_default();
    Ok(MarketHistory {
        currencies,
        favorites,
        archive_end,
    })
}

pub const FAVORITES_KEY: &str = "market_favorites";

#[cfg(test)]
mod tests {
    use super::*;
    use crate::storage::{open_in_memory, save_preference};

    #[test]
    fn reads_hourly_ggg_quotes_and_python_favorites() {
        let conn = open_in_memory().unwrap();
        let hour = chrono::Utc::now().timestamp().div_euclid(3600) * 3600;
        let raw = serde_json::json!({
            "volume_traded": { (EXALTED_ORB): 20, (DIVINE_ORB): 2 }
        })
        .to_string();
        for seen in [hour - 3600, hour] {
            conn.execute(
                "INSERT INTO stats(league, source, seen, item, unit, raw) VALUES ('Standard', 'GGG', ?1, ?2, ?3, ?4)",
                params![seen, EXALTED_ORB, DIVINE_ORB, raw],
            ).unwrap();
        }
        let favorite = serde_json::to_string(&[EXALTED_ORB]).unwrap();
        save_preference(&conn, "market_favorites", &favorite).unwrap();
        let result = market_history(&conn, "Standard", 1, false).unwrap();
        assert_eq!(result.favorites, [EXALTED_ORB]);
        let exalted = result
            .currencies
            .iter()
            .find(|row| row.id == EXALTED_ORB)
            .unwrap();
        assert_eq!(exalted.points, [(hour - 3600, 0.1)]);
    }

    #[test]
    fn archived_history_ends_at_last_saved_hour() {
        let conn = open_in_memory().unwrap();
        let last_hour = 1_700_002_800;
        let raw = serde_json::json!({"volume_traded": { (EXALTED_ORB): 20, (DIVINE_ORB): 2 }}).to_string();
        for seen in [last_hour - 7 * 3600, last_hour - 3600, last_hour] {
            conn.execute(
                "INSERT INTO stats(league, source, seen, item, unit, raw) VALUES ('Forbidden Rites', 'GGG', ?1, ?2, ?3, ?4)",
                params![seen, EXALTED_ORB, DIVINE_ORB, raw],
            ).unwrap();
        }
        let result = market_history(&conn, "Forbidden Rites", 1, true).unwrap();
        assert_eq!(result.archive_end, Some(last_hour + 3600));
        let exalted = result.currencies.iter().find(|row| row.id == EXALTED_ORB).unwrap();
        assert_eq!(exalted.points, [(last_hour - 3600, 0.1), (last_hour, 0.1)]);
    }
}

pub fn craft_prices(conn: &Connection, league: &str) -> Result<HashMap<String, f64>, CoreError> {
    let cutoff = chrono::Utc::now().timestamp() - 24 * 3600;
    let mut statement = conn.prepare(
        "SELECT item, unit, seen, raw FROM stats WHERE league = ?1 AND source = 'GGG'
         AND seen >= ?2 AND (item IN (?3, ?4) OR unit IN (?3, ?4)) ORDER BY seen DESC",
    )?;
    let markets = statement
        .query_map(params![league, cutoff, EXALTED_ORB, DIVINE_ORB], |row| {
            Ok(MarketRow {
                item: row.get(0)?,
                unit: row.get(1)?,
                seen: row.get(2)?,
                raw: row.get(3)?,
            })
        })?
        .collect::<Result<Vec<_>, _>>()?;
    let mut exalted = HashMap::from([(EXALTED_ORB.to_owned(), 1.0)]);
    let mut divine = HashMap::new();
    for rate in historical_rates(&markets) {
        let target = match rate.get.as_str() {
            EXALTED_ORB => &mut exalted,
            DIVINE_ORB => &mut divine,
            _ => continue,
        };
        if let Some(price) = rate.rate.to_f64() {
            target.entry(rate.give).or_insert(price);
        }
    }
    if let Some(conversion) = exalted.get(DIVINE_ORB).copied() {
        for (item, price) in divine {
            exalted.entry(item).or_insert(price * conversion);
        }
    }
    Ok(exalted)
}
