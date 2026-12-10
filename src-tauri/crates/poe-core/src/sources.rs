use std::collections::HashSet;
use std::path::Path;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use chrono::{DateTime, Local, Utc};
use reqwest::header::{HeaderMap, HeaderValue, ACCEPT, IF_NONE_MATCH, USER_AGENT};
use reqwest::{Client, StatusCode};
use rusqlite::{params, Connection, OptionalExtension};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::error::CoreError;
use crate::storage::{list_leagues, open_db, replace_leagues, LeagueCatalog};

pub const GGG_URL: &str = "https://web.poecdn.com/api/currency-exchange/poe2";
pub const NINJA_URL: &str = "https://poe.ninja/poe2/api/economy";
const GGG_TRADE_LEAGUES_URL: &str = "https://www.pathofexile.com/api/trade2/data/leagues";
const LEAGUE_CACHE_SECONDS: i64 = 900;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq)]
pub struct StatRow {
    pub league: String,
    pub source: String,
    pub seen: i64,
    pub category: String,
    pub item: String,
    pub unit: String,
    pub name: String,
    pub price: Option<f64>,
    pub volume: Option<f64>,
    pub raw: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct MarketStatus {
    pub league: String,
    pub latest_hour: Option<i64>,
    pub latest_hour_label: String,
    pub last_checked: Option<i64>,
    pub last_checked_label: String,
    pub freshness_label: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct RefreshResult {
    pub message: String,
    pub status: MarketStatus,
}

pub fn now_epoch() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs() as i64)
        .unwrap_or(0)
}

pub fn build_http_client() -> Result<Client, CoreError> {
    Ok(Client::builder().timeout(Duration::from_secs(12)).build()?)
}

pub fn format_stamp(epoch: i64, use_utc: bool) -> String {
    if let Some(dt) = DateTime::<Utc>::from_timestamp(epoch, 0) {
        if use_utc {
            return dt.format("%Y-%m-%d %H:%M:%S UTC").to_string();
        }
        return dt
            .with_timezone(&Local)
            .format("%Y-%m-%d %H:%M:%S")
            .to_string();
    }
    epoch.to_string()
}

pub fn format_time_hm(epoch: i64, use_utc: bool) -> String {
    if let Some(dt) = DateTime::<Utc>::from_timestamp(epoch, 0) {
        if use_utc {
            return dt.format("%H:%M").to_string();
        }
        return dt.with_timezone(&Local).format("%H:%M").to_string();
    }
    String::new()
}

pub fn format_time_hms(epoch: i64, use_utc: bool) -> String {
    if let Some(dt) = DateTime::<Utc>::from_timestamp(epoch, 0) {
        if use_utc {
            return dt.format("%H:%M:%S").to_string();
        }
        return dt.with_timezone(&Local).format("%H:%M:%S").to_string();
    }
    String::new()
}

fn parse_max_age(cache_control: &str) -> Option<i64> {
    let lower = cache_control.to_ascii_lowercase();
    let idx = lower.find("max-age=")?;
    let rest = &lower[idx + 8..];
    let digits: String = rest.chars().take_while(|c| c.is_ascii_digit()).collect();
    digits.parse::<i64>().ok()
}

fn parse_retry_after(retry: &str, now: i64) -> Option<i64> {
    if let Ok(seconds) = retry.trim().parse::<i64>() {
        return Some(seconds);
    }
    if let Ok(dt) = DateTime::parse_from_rfc2822(retry.trim()) {
        return Some(dt.timestamp() - now);
    }
    None
}

fn host_from_url(url: &str) -> String {
    url.split('/').nth(2).unwrap_or(url).to_string()
}

pub async fn fetch_json(
    db_path: &Path,
    client: &Client,
    url: &str,
    contact: &str,
    interval: i64,
    use_utc: bool,
) -> Result<(Value, i64), CoreError> {
    let now = now_epoch();
    let host = host_from_url(url);

    let cached: Option<(Option<String>, Option<String>, Option<i64>, Option<i64>)> = {
        let conn = open_db(db_path)?;
        let row: Option<(Option<String>, Option<String>, Option<i64>, Option<i64>)> = conn
            .query_row(
                "SELECT body, etag, received, until FROM cache WHERE url = ?1",
                params![url],
                |r| Ok((r.get(0)?, r.get(1)?, r.get(2)?, r.get(3)?)),
            )
            .optional()?;

        if let Some((Some(body), _, Some(received), Some(until))) = &row {
            if now < *until {
                let parsed: Value = serde_json::from_str(body)?;
                return Ok((parsed, *received));
            }
        }

        let claimed = conn.execute(
            "INSERT INTO cooldown (host, until) VALUES (?1, ?2)
             ON CONFLICT(host) DO UPDATE SET until = excluded.until
             WHERE cooldown.until <= ?3",
            params![&host, now + 5, now],
        )?;

        if claimed == 0 {
            let until: i64 = conn.query_row(
                "SELECT until FROM cooldown WHERE host = ?1",
                params![&host],
                |r| r.get(0),
            )?;
            return Err(CoreError::FetchCooldown {
                host,
                until,
                until_label: format_stamp(until, use_utc),
            });
        }

        row
    };

    let ua_str = if contact.trim().is_empty() {
        "PoE2-Market-Scanner/1.0".to_string()
    } else {
        format!("PoE2-Market-Scanner/1.0 (contact: {})", contact.trim())
    };

    let mut headers = HeaderMap::new();
    headers.insert(
        USER_AGENT,
        HeaderValue::from_str(&ua_str)
            .unwrap_or_else(|_| HeaderValue::from_static("PoE2-Market-Scanner/1.0")),
    );
    headers.insert(ACCEPT, HeaderValue::from_static("application/json"));
    if let Some((_, Some(etag), _, _)) = &cached {
        if let Ok(val) = HeaderValue::from_str(etag) {
            headers.insert(IF_NONE_MATCH, val);
        }
    }

    let response = client.get(url).headers(headers).send().await;
    let resp = match response {
        Ok(r) => r,
        Err(err) => {
            return Err(CoreError::Message(format!("{host}: {err}")));
        }
    };

    let status = resp.status();
    let resp_headers = resp.headers().clone();

    if status == StatusCode::NOT_MODIFIED {
        if let Some((Some(body), Some(etag), Some(received), _)) = cached {
            let parsed: Value = serde_json::from_str(&body)?;
            let cache_control = resp_headers
                .get("cache-control")
                .and_then(|v| v.to_str().ok())
                .unwrap_or("");
            let max_age = parse_max_age(cache_control).unwrap_or(0);
            let until = now + interval.max(max_age);
            let conn = open_db(db_path)?;
            conn.execute(
                "INSERT OR REPLACE INTO cache (url, body, etag, received, until) VALUES (?1, ?2, ?3, ?4, ?5)",
                params![url, body, etag, received, until],
            )?;
            return Ok((parsed, received));
        }
    }

    if !status.is_success() {
        let base_delay = if status == StatusCode::TOO_MANY_REQUESTS {
            3600
        } else {
            300
        };
        let retry_delay = resp_headers
            .get("retry-after")
            .and_then(|v| v.to_str().ok())
            .and_then(|s| parse_retry_after(s, now))
            .unwrap_or(0);
        let delay = base_delay.max(retry_delay);
        let until = now + delay;
        let conn = open_db(db_path)?;
        conn.execute(
            "INSERT OR REPLACE INTO cooldown (host, until) VALUES (?1, ?2)",
            params![&host, until],
        )?;
        return Err(CoreError::Message(format!(
            "{host}: HTTP {}. Повтор после {}.",
            status.as_u16(),
            format_stamp(until, use_utc)
        )));
    }

    let etag = resp_headers
        .get("etag")
        .and_then(|v| v.to_str().ok())
        .map(str::to_string);
    let cache_control = resp_headers
        .get("cache-control")
        .and_then(|v| v.to_str().ok())
        .unwrap_or("")
        .to_string();

    let body_text = resp
        .text()
        .await
        .map_err(|e| CoreError::Message(format!("{host}: {e}")))?;
    let data: Value = serde_json::from_str(&body_text)
        .map_err(|e| CoreError::Message(format!("{host}: некорректный JSON ({e})")))?;

    let max_age = parse_max_age(&cache_control).unwrap_or(0);
    let until = now + interval.max(max_age);
    let conn = open_db(db_path)?;
    conn.execute(
        "INSERT OR REPLACE INTO cache (url, body, etag, received, until) VALUES (?1, ?2, ?3, ?4, ?5)",
        params![url, body_text, etag, now, until],
    )?;

    Ok((data, now))
}

pub fn save_stats(conn: &mut Connection, rows: &[StatRow]) -> Result<(), CoreError> {
    if rows.is_empty() {
        return Ok(());
    }
    let tx = conn.transaction()?;
    {
        let mut stmt = tx.prepare(
            "INSERT OR REPLACE INTO stats (league, source, seen, category, item, unit, name, price, volume, raw)
             VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10)",
        )?;
        for row in rows {
            stmt.execute(params![
                row.league,
                row.source,
                row.seen,
                row.category,
                row.item,
                row.unit,
                row.name,
                row.price,
                row.volume,
                row.raw,
            ])?;
        }
    }
    tx.commit()?;
    Ok(())
}

pub fn parse_ggg_markets(data: &Value, cursor: Option<i64>) -> Result<(i64, Vec<StatRow>), CoreError> {
    let following = data
        .get("next_change_id")
        .and_then(|v| {
            v.as_i64()
                .or_else(|| v.as_str().and_then(|s| s.parse::<i64>().ok()))
        })
        .ok_or_else(|| CoreError::Message("В ответе GGG отсутствует next_change_id.".to_string()))?;

    let markets = data
        .get("markets")
        .and_then(Value::as_array)
        .ok_or_else(|| CoreError::Message("В ответе GGG отсутствует список markets.".to_string()))?;

    let hour = cursor.unwrap_or(following - 3600);
    let mut rows = Vec::with_capacity(markets.len());

    for market in markets {
        let league = market
            .get("league")
            .and_then(Value::as_str)
            .ok_or_else(|| CoreError::Message("Рынок GGG без поля league.".to_string()))?;
        let pair = market
            .get("market_pair")
            .and_then(Value::as_array)
            .filter(|p| p.len() == 2)
            .ok_or_else(|| CoreError::Message("Рынок GGG без пары валют.".to_string()))?;
        let a = pair[0].as_str().unwrap_or_default().to_string();
        let b = pair[1].as_str().unwrap_or_default().to_string();

        let volumes = market.get("volume_traded").and_then(Value::as_object);
        let volume = volumes.and_then(|v| v.get(&a)).and_then(Value::as_f64);
        let other = volumes.and_then(|v| v.get(&b)).and_then(Value::as_f64);
        let rate = match (other, volume) {
            (Some(o), Some(v)) if v != 0.0 => Some(o / v),
            _ => None,
        };

        rows.push(StatRow {
            league: league.to_string(),
            source: "GGG".to_string(),
            seen: hour,
            category: "Часовой дайджест".to_string(),
            item: a.clone(),
            unit: b,
            name: a,
            price: rate,
            volume,
            raw: serde_json::to_string(market)?,
        });
    }

    Ok((following, rows))
}

pub async fn fetch_ninja_leagues(
    db_path: &Path,
    client: &Client,
    contact: &str,
    use_utc: bool,
) -> Result<Vec<(String, String)>, CoreError> {
    let url = format!("{NINJA_URL}/leagues");
    let (data, _) = fetch_json(db_path, client, &url, contact, LEAGUE_CACHE_SECONDS, use_utc).await?;
    parse_league_entries(&data, "name", "poe.ninja")
}

fn parse_league_entries(
    data: &Value,
    name_field: &str,
    source: &str,
) -> Result<Vec<(String, String)>, CoreError> {
    let arr = data
        .as_array()
        .filter(|entries| !entries.is_empty())
        .ok_or_else(|| CoreError::Message(format!("{source}: отсутствует список лиг.")))?;

    let mut result = Vec::with_capacity(arr.len());
    for row in arr {
        let id = row
            .get("id")
            .and_then(Value::as_str)
            .filter(|id| !id.trim().is_empty())
            .ok_or_else(|| CoreError::Message(format!("{source}: в записи лиги отсутствует id.")))?;
        let name = row
            .get(name_field)
            .and_then(Value::as_str)
            .filter(|name| !name.trim().is_empty())
            .ok_or_else(|| CoreError::Message(format!("{source}: в записи лиги отсутствует название.")))?;
        result.push((id.to_string(), name.to_string()));
    }
    Ok(result)
}

fn merge_league_entries(
    trade: Vec<(String, String)>,
    ninja: Vec<(String, String)>,
) -> Vec<(String, String)> {
    let mut ids = HashSet::new();
    let mut names = HashSet::new();
    let mut entries: Vec<_> = trade
        .into_iter()
        .chain(ninja)
        .filter(|(id, name)| {
            let id = id.to_lowercase();
            let name = name.to_lowercase();
            if ids.contains(&id) || names.contains(&name) {
                return false;
            }
            ids.insert(id);
            names.insert(name);
            true
        })
        .collect();
    entries.sort_by_key(|(id, _)| {
        let id = id.to_ascii_lowercase();
        match id.as_str() {
            "standard" => 2,
            "hardcore" => 3,
            _ if id.starts_with("hc ") || id.starts_with("hardcore ") || id.starts_with("ssf ") => 1,
            _ => 0,
        }
    });
    entries
}

pub async fn refresh_league_catalog(
    db_path: &Path,
    client: &Client,
    use_utc: bool,
) -> Result<LeagueCatalog, CoreError> {
    let (trade, ninja) = tokio::join!(
        fetch_json(db_path, client, GGG_TRADE_LEAGUES_URL, "", LEAGUE_CACHE_SECONDS, use_utc),
        fetch_ninja_leagues(db_path, client, "", use_utc)
    );
    let trade = trade.and_then(|(data, _)| parse_league_entries(&data["result"], "text", "GGG"));
    let entries = match (trade, ninja) {
        (Ok(trade), Ok(ninja)) => merge_league_entries(trade, ninja),
        (Ok(trade), Err(_)) => merge_league_entries(trade, Vec::new()),
        (Err(_), Ok(ninja)) => merge_league_entries(Vec::new(), ninja),
        (Err(trade), Err(ninja)) => return Err(CoreError::Message(format!("{trade} {ninja}"))),
    };
    let mut conn = open_db(db_path)?;
    let _ = replace_leagues(&mut conn, &entries)?;
    list_leagues(&conn)
}

pub async fn fetch_ggg_hour(
    db_path: &Path,
    client: &Client,
    contact: &str,
    cursor: Option<i64>,
    interval: i64,
    use_utc: bool,
) -> Result<(i64, usize), CoreError> {
    let url = match cursor {
        Some(c) => format!("{GGG_URL}/{c}"),
        None => GGG_URL.to_string(),
    };
    let (data, received_at) = fetch_json(db_path, client, &url, contact, interval, use_utc).await?;
    let (following, rows) = parse_ggg_markets(&data, cursor)?;

    if cursor == Some(following) && rows.is_empty() {
        let conn = open_db(db_path)?;
        conn.execute(
            "UPDATE cache SET until = MIN(until, ?1) WHERE url = ?2",
            params![received_at + interval.min(300), url],
        )?;
        return Ok((following, 0));
    }

    let count = rows.len();
    let mut conn = open_db(db_path)?;
    save_stats(&mut conn, &rows)?;
    if cursor.is_some() {
        conn.execute(
            "UPDATE cache SET until = MAX(until, ?1) WHERE url = ?2",
            params![now_epoch() + 3 * 3600, url],
        )?;
    }
    Ok((following, count))
}

pub fn latest_snapshot(conn: &Connection, league: &str) -> Result<Option<i64>, CoreError> {
    let hour: Option<i64> = conn
        .query_row(
            "SELECT MAX(seen) FROM stats WHERE league = ?1 AND source = 'GGG'",
            params![league],
            |r| r.get(0),
        )
        .optional()?
        .flatten();
    Ok(hour)
}

pub fn get_market_status(
    conn: &Connection,
    league: &str,
    use_utc: bool,
) -> Result<MarketStatus, CoreError> {
    let latest_hour = latest_snapshot(conn, league)?;
    let last_checked: Option<i64> = conn
        .query_row(
            "SELECT checked FROM ggg_checks WHERE league = ?1",
            params![league],
            |r| r.get(0),
        )
        .optional()?;

    let freshness_label = match latest_hour {
        None => "Нет данных GGG".to_string(),
        Some(hour) => {
            let received: Option<i64> = conn
                .query_row(
                    "SELECT received FROM cache WHERE url = ?1",
                    params![format!("{GGG_URL}/{hour}")],
                    |r| r.get(0),
                )
                .optional()?;
            match received {
                None => "Время обновления неизвестно".to_string(),
                Some(ts) => {
                    let zone = if use_utc { " UTC" } else { "" };
                    format!("Данные обновлены в {}{}", format_time_hm(ts, use_utc), zone)
                }
            }
        }
    };

    let latest_hour_label = match latest_hour {
        Some(h) => format_stamp(h, use_utc),
        None => "Нет данных".to_string(),
    };
    let last_checked_label = match last_checked {
        Some(ts) => format_stamp(ts, use_utc),
        None => "Ещё не выполнялась".to_string(),
    };

    Ok(MarketStatus {
        league: league.to_string(),
        latest_hour,
        latest_hour_label,
        last_checked,
        last_checked_label,
        freshness_label,
    })
}

pub async fn check_latest_ggg(
    db_path: &Path,
    client: &Client,
    league: &str,
    use_utc: bool,
) -> Result<RefreshResult, CoreError> {
    let now = now_epoch();
    let hour = (now / 3600 - 1) * 3600;
    let start = format_time_hm(hour, use_utc);
    let end = format_time_hm(hour + 3600, use_utc);
    let zone = if use_utc { " UTC" } else { "" };
    let period = format!("{start}–{end}{zone}");

    {
        let conn = open_db(db_path)?;
        if latest_snapshot(&conn, league)? == Some(hour) {
            conn.execute(
                "INSERT OR REPLACE INTO ggg_checks (league, checked) VALUES (?1, ?2)",
                params![league, now],
            )?;
            let status = get_market_status(&conn, league, use_utc)?;
            return Ok(RefreshResult {
                message: format!("Цены за {period} уже загружены."),
                status,
            });
        }
    }

    let fetch_res = fetch_ggg_hour(db_path, client, "", Some(hour), 300, use_utc).await;
    let conn = open_db(db_path)?;
    conn.execute(
        "INSERT OR REPLACE INTO ggg_checks (league, checked) VALUES (?1, ?2)",
        params![league, now_epoch()],
    )?;

    let message = match fetch_res {
        Ok(_) => {
            if latest_snapshot(&conn, league)? == Some(hour) {
                format!("Цены за {period} загружены.")
            } else {
                format!("Для лиги «{league}» пока нет цен за {period}.")
            }
        }
        Err(CoreError::FetchCooldown { until, .. }) => {
            format!(
                "Попробуйте обновить цены после {}{}.",
                format_time_hms(until, use_utc),
                zone
            )
        }
        Err(err) => return Err(err),
    };

    let status = get_market_status(&conn, league, use_utc)?;
    Ok(RefreshResult { message, status })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::storage::open_in_memory;
    use serde_json::json;

    #[test]
    fn new_trade_league_becomes_default_while_ninja_still_lists_permanent_leagues() {
        let trade = json!([
            {"id": "Standard", "text": "Standard"},
            {"id": "Hardcore", "text": "Hardcore"},
            {"id": "HC New League", "text": "HC New League"},
            {"id": "New League", "text": "New League"}
        ]);
        let ninja = json!([
            {"id": "Standard", "name": "Standard"},
            {"id": "Hardcore", "name": "Hardcore"},
            {"id": "SSF New League", "name": "SSF New League"}
        ]);
        let merged = merge_league_entries(
            parse_league_entries(&trade, "text", "GGG").unwrap(),
            parse_league_entries(&ninja, "name", "poe.ninja").unwrap(),
        );
        let mut conn = open_in_memory().unwrap();
        replace_leagues(&mut conn, &merged).unwrap();
        let catalog = list_leagues(&conn).unwrap();
        assert_eq!(catalog.latest, "New League");
        assert_eq!(
            catalog.leagues,
            vec!["New League", "HC New League", "SSF New League", "Standard", "Hardcore"]
        );
    }

    #[test]
    fn formats_utc_stamp() {
        assert_eq!(format_stamp(1_700_000_000, true), "2023-11-14 22:13:20 UTC");
        assert_eq!(format_time_hm(1_700_000_000, true), "22:13");
        assert_eq!(format_time_hms(1_700_000_000, true), "22:13:20");
    }

    #[test]
    fn parses_ggg_markets_and_computes_rate() {
        let payload = json!({
            "next_change_id": 1700003600,
            "markets": [
                {
                    "league": "Standard",
                    "market_pair": ["divine", "exalted"],
                    "volume_traded": { "divine": 10.0, "exalted": 850.0 }
                },
                {
                    "league": "Standard",
                    "market_pair": ["chaos", "exalted"],
                    "volume_traded": { "chaos": 0.0, "exalted": 100.0 }
                }
            ]
        });

        let (following, rows) = parse_ggg_markets(&payload, None).unwrap();
        assert_eq!(following, 1_700_003_600);
        assert_eq!(rows.len(), 2);
        assert_eq!(rows[0].seen, 1_700_000_000);
        assert_eq!(rows[0].item, "divine");
        assert_eq!(rows[0].unit, "exalted");
        assert_eq!(rows[0].price, Some(85.0));
        assert_eq!(rows[0].volume, Some(10.0));
        assert_eq!(rows[1].price, None);
    }

    #[test]
    fn market_status_handles_empty_and_populated_db() {
        let mut conn = open_in_memory().unwrap();
        let empty = get_market_status(&conn, "Standard", true).unwrap();
        assert_eq!(empty.latest_hour, None);
        assert_eq!(empty.freshness_label, "Нет данных GGG");
        assert_eq!(empty.latest_hour_label, "Нет данных");
        assert_eq!(empty.last_checked_label, "Ещё не выполнялась");

        let rows = vec![StatRow {
            league: "Standard".to_string(),
            source: "GGG".to_string(),
            seen: 1_700_000_000,
            category: "Часовой дайджест".to_string(),
            item: "divine".to_string(),
            unit: "exalted".to_string(),
            name: "divine".to_string(),
            price: Some(85.0),
            volume: Some(10.0),
            raw: "{}".to_string(),
        }];
        save_stats(&mut conn, &rows).unwrap();
        conn.execute(
            "INSERT INTO cache (url, body, etag, received, until) VALUES (?1, '{}', NULL, ?2, ?3)",
            params![format!("{GGG_URL}/1700000000"), 1_700_000_120_i64, 1_700_003_600_i64],
        )
        .unwrap();
        conn.execute(
            "INSERT INTO ggg_checks (league, checked) VALUES ('Standard', 1700000120)",
            [],
        )
        .unwrap();

        let populated = get_market_status(&conn, "Standard", true).unwrap();
        assert_eq!(populated.latest_hour, Some(1_700_000_000));
        assert_eq!(populated.freshness_label, "Данные обновлены в 22:15 UTC");
        assert_eq!(populated.latest_hour_label, "2023-11-14 22:13:20 UTC");
        assert_eq!(populated.last_checked_label, "2023-11-14 22:15:20 UTC");
    }
}

pub async fn poll_ggg_history(
    db_path: &Path,
    client: &Client,
    league: &str,
    hours: i64,
    use_utc: bool,
) -> Result<bool, CoreError> {
    let now = now_epoch();
    let boundary = now.div_euclid(3600) * 3600;
    let next = {
        let conn = open_db(db_path)?;
        let mut query = conn.prepare(
            "SELECT EXISTS(SELECT 1 FROM stats WHERE league = ?1 AND source = 'GGG' AND seen = ?2),
                    EXISTS(SELECT 1 FROM cache WHERE url = ?3 AND until > ?4)",
        )?;
        let mut next = None;
        for offset in 1..=hours.clamp(3, 169) {
            let hour = boundary - offset * 3600;
            let url = format!("{GGG_URL}/{hour}");
            let (saved, cached): (bool, bool) = query.query_row(
                params![league, hour, url, now],
                |row| Ok((row.get(0)?, row.get(1)?)),
            )?;
            if !cached && !saved {
                next = Some((hour, if offset == 1 { 300 } else { 3600 }));
                break;
            }
        }
        next
    };
    let Some((hour, interval)) = next else { return Ok(false) };
    match fetch_ggg_hour(db_path, client, "", Some(hour), interval, use_utc).await {
        Ok((_, added)) => {
            let conn = open_db(db_path)?;
            conn.execute(
                "INSERT OR REPLACE INTO ggg_checks (league, checked) VALUES (?1, ?2)",
                params![league, now_epoch()],
            )?;
            Ok(added > 0)
        }
        Err(CoreError::FetchCooldown { .. }) => Ok(false),
        Err(error) => Err(error),
    }
}
