use std::collections::HashSet;
use std::path::Path;

use rusqlite::{params, Connection, OptionalExtension};
use serde::{Deserialize, Serialize};

use crate::error::CoreError;

const SCHEMA_SQL: &str = r#"
CREATE TABLE IF NOT EXISTS preferences (name TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS ggg_checks (league TEXT PRIMARY KEY, checked INTEGER NOT NULL);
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
CREATE TABLE IF NOT EXISTS past_leagues (name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS craft_ninja_builds (
  league TEXT NOT NULL, url TEXT NOT NULL, class TEXT NOT NULL, build TEXT NOT NULL,
  PRIMARY KEY (league, url)
);
CREATE TABLE IF NOT EXISTS trade_search_filters (
  name TEXT PRIMARY KEY NOT NULL, url TEXT NOT NULL
);
"#;

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct AppSettings {
    pub startup: String,
    pub theme: String,
    pub last_tab: String,
    pub remember_league: bool,
    pub last_league: String,
    pub auto_update: bool,
    pub use_utc: bool,
}

impl Default for AppSettings {
    fn default() -> Self {
        Self {
            startup: "flip".to_string(),
            theme: "classic".to_string(),
            last_tab: "flip".to_string(),
            remember_league: true,
            last_league: String::new(),
            auto_update: true,
            use_utc: false,
        }
    }
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct LeagueEntry {
    pub id: String,
    pub name: String,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct LeagueCatalog {
    pub leagues: Vec<String>,
    pub latest: String,
    pub catalog: Vec<LeagueEntry>,
}

fn init_connection(conn: Connection) -> Result<Connection, CoreError> {
    conn.execute_batch(
        "PRAGMA journal_mode = WAL; PRAGMA busy_timeout = 5000;",
    )?;
    conn.execute_batch(SCHEMA_SQL)?;
    Ok(conn)
}

pub fn open_db(path: &Path) -> Result<Connection, CoreError> {
    if let Some(parent) = path.parent() {
        if !parent.as_os_str().is_empty() {
            std::fs::create_dir_all(parent)?;
        }
    }
    let conn = Connection::open(path)?;
    init_connection(conn)
}

pub fn open_in_memory() -> Result<Connection, CoreError> {
    let conn = Connection::open_in_memory()?;
    init_connection(conn)
}

pub fn get_preference(conn: &Connection, name: &str, default: &str) -> Result<String, CoreError> {
    let value: Option<String> = conn
        .query_row(
            "SELECT value FROM preferences WHERE name = ?1",
            params![name],
            |row| row.get(0),
        )
        .optional()?;
    Ok(value.unwrap_or_else(|| default.to_string()))
}

pub fn save_preference(conn: &Connection, name: &str, value: &str) -> Result<(), CoreError> {
    let existing: Option<String> = conn
        .query_row(
            "SELECT value FROM preferences WHERE name = ?1",
            params![name],
            |row| row.get(0),
        )
        .optional()?;
    if existing.as_deref() != Some(value) {
        conn.execute(
            "INSERT OR REPLACE INTO preferences (name, value) VALUES (?1, ?2)",
            params![name, value],
        )?;
    }
    Ok(())
}

pub fn load_settings(conn: &Connection) -> Result<AppSettings, CoreError> {
    Ok(AppSettings {
        theme: get_preference(conn, "theme", "classic")?,
        startup: get_preference(conn, "startup", "flip")?,
        last_tab: get_preference(conn, "last_tab", "flip")?,
        remember_league: get_preference(conn, "remember_league", "1")? == "1",
        last_league: get_preference(conn, "last_league", "")?,
        auto_update: get_preference(conn, "auto_update", "1")? == "1",
        use_utc: get_preference(conn, "use_utc", "0")? == "1",
    })
}

pub fn save_settings(conn: &Connection, settings: &AppSettings) -> Result<(), CoreError> {
    conn.execute(
        "INSERT INTO preferences (name, value) VALUES
         ('startup', ?1), ('last_tab', ?2), ('remember_league', ?3),
         ('last_league', ?4), ('auto_update', ?5), ('use_utc', ?6), ('theme', ?7)
         ON CONFLICT(name) DO UPDATE SET value = excluded.value
         WHERE preferences.value IS NOT excluded.value",
        params![
            settings.startup,
            settings.last_tab,
            if settings.remember_league { "1" } else { "0" },
            if settings.remember_league { settings.last_league.as_str() } else { "" },
            if settings.auto_update { "1" } else { "0" },
            if settings.use_utc { "1" } else { "0" },
            settings.theme,
        ],
    )?;
    Ok(())
}

pub fn replace_leagues(conn: &mut Connection, entries: &[(String, String)]) -> Result<bool, CoreError> {
    if entries.is_empty() {
        return Ok(false);
    }
    let previous: Vec<(String, String)> = {
        let mut stmt = conn.prepare("SELECT id, name FROM leagues ORDER BY rowid")?;
        let rows = stmt.query_map([], |row| Ok((row.get(0)?, row.get(1)?)))?;
        rows.collect::<Result<Vec<_>, _>>()?
    };
    if previous == entries {
        return Ok(false);
    }
    let tx = conn.transaction()?;
    for (_, name) in previous {
        if !is_private_history_league(&name) {
            tx.execute("INSERT OR IGNORE INTO past_leagues (name) VALUES (?1)", [&name])?;
        }
    }
    tx.execute("DELETE FROM leagues", [])?;
    {
        let mut stmt = tx.prepare("INSERT INTO leagues (id, name) VALUES (?1, ?2)")?;
        for (id, name) in entries {
            stmt.execute(params![id, name])?;
        }
    }
    tx.commit()?;
    Ok(true)
}

pub fn list_leagues(conn: &Connection) -> Result<LeagueCatalog, CoreError> {
    let catalog: Vec<LeagueEntry> = {
        let mut stmt = conn.prepare("SELECT id, name FROM leagues ORDER BY rowid")?;
        let rows = stmt.query_map([], |row| {
            Ok(LeagueEntry {
                id: row.get(0)?,
                name: row.get(1)?,
            })
        })?;
        rows.collect::<Result<Vec<_>, _>>()?
    };

    let saved: Vec<String> = {
        let mut stmt = conn.prepare(
            "SELECT league FROM stats WHERE source='GGG' GROUP BY league ORDER BY MAX(seen) DESC, league",
        )?;
        let rows = stmt.query_map([], |row| row.get(0))?;
        rows.collect::<Result<Vec<_>, _>>()?
    };
    let past: Vec<String> = {
        let mut stmt = conn.prepare("SELECT name FROM past_leagues ORDER BY rowid DESC")?;
        let rows = stmt.query_map([], |row| row.get(0))?;
        rows.collect::<Result<Vec<_>, _>>()?
    };

    let latest = catalog
        .first()
        .map(|entry| entry.name.clone())
        .unwrap_or_else(|| "Standard".to_string());

    let mut seen = HashSet::new();
    let mut leagues = Vec::new();
    for name in catalog
        .iter()
        .map(|entry| entry.name.as_str())
        .chain(["Standard", "Hardcore"])
        .chain(past.iter().map(String::as_str))
        .chain(saved.iter().map(String::as_str).filter(|name| !is_private_history_league(name)))
    {
        if !name.is_empty() && seen.insert(name.to_string()) {
            leagues.push(name.to_string());
        }
    }

    Ok(LeagueCatalog {
        leagues,
        latest,
        catalog,
    })
}

fn is_private_history_league(name: &str) -> bool {
    name.rsplit_once(" (PL")
        .and_then(|(_, suffix)| suffix.strip_suffix(')'))
        .is_some_and(|id| !id.is_empty() && id.bytes().all(|character| character.is_ascii_digit()))
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn preferences_and_settings_round_trip() {
        let conn = open_in_memory().unwrap();
        assert_eq!(get_preference(&conn, "missing", "fallback").unwrap(), "fallback");
        save_preference(&conn, "startup", "market").unwrap();
        assert_eq!(get_preference(&conn, "startup", "flip").unwrap(), "market");

        let mut settings = load_settings(&conn).unwrap();
        assert_eq!(settings.theme, "classic");
        assert_eq!(settings.startup, "market");
        assert!(settings.remember_league);
        assert!(settings.auto_update);
        assert!(!settings.use_utc);

        settings.theme = "parchment".to_string();
        settings.use_utc = true;
        settings.remember_league = false;
        settings.last_league = "Standard".to_string();
        save_settings(&conn, &settings).unwrap();

        let reloaded = load_settings(&conn).unwrap();
        assert_eq!(reloaded.theme, "parchment");
        assert!(reloaded.use_utc);
        assert!(!reloaded.remember_league);
        assert_eq!(reloaded.last_league, "");
    }

    #[test]
    fn league_catalog_orders_and_deduplicates() {
        let mut conn = open_in_memory().unwrap();
        let initial = list_leagues(&conn).unwrap();
        assert_eq!(initial.latest, "Standard");
        assert_eq!(initial.leagues, vec!["Standard", "Hardcore"]);

        let changed = replace_leagues(
            &mut conn,
            &[
                ("dawn".to_string(), "Dawn of the Hunt".to_string()),
                ("Standard".to_string(), "Standard".to_string()),
            ],
        )
        .unwrap();
        assert!(changed);

        let same = replace_leagues(
            &mut conn,
            &[
                ("dawn".to_string(), "Dawn of the Hunt".to_string()),
                ("Standard".to_string(), "Standard".to_string()),
            ],
        )
        .unwrap();
        assert!(!same);

        let catalog = list_leagues(&conn).unwrap();
        assert_eq!(catalog.latest, "Dawn of the Hunt");
        assert_eq!(
            catalog.leagues,
            vec!["Dawn of the Hunt", "Standard", "Hardcore"]
        );
        replace_leagues(
            &mut conn,
            &[("Standard".into(), "Standard".into())],
        ).unwrap();
        let catalog = list_leagues(&conn).unwrap();
        assert_eq!(catalog.latest, "Standard");
        assert_eq!(catalog.leagues, ["Standard", "Hardcore", "Dawn of the Hunt"]);
    }

    #[test]
    fn archived_private_leagues_do_not_appear_in_the_picker() {
        let conn = open_in_memory().unwrap();
        for league in ["Private League (PL12345)", "Forbidden Rites", "Standard"] {
            conn.execute(
                "INSERT INTO stats (league, source, seen, category, item, unit, name, raw)
                 VALUES (?1, 'GGG', 3600, 'test', 'divine', 'exalted', 'Divine', '{}')",
                params![league],
            ).unwrap();
        }
        let catalog = list_leagues(&conn).unwrap();
        assert_eq!(catalog.leagues, vec!["Standard", "Hardcore", "Forbidden Rites"]);
        assert_eq!(catalog.latest, "Standard");
    }
}

pub fn list_craft_builds(conn: &Connection, league: &str, class: &str) -> Result<Vec<serde_json::Value>, CoreError> {
    let mut stmt = conn.prepare("SELECT build FROM craft_ninja_builds WHERE league = ?1 AND class = ?2")?;
    let rows = stmt.query_map(params![league, class], |row| row.get::<_, String>(0))?;
    rows.map(|row| Ok(serde_json::from_str(&row?)?)).collect()
}

pub fn save_craft_build(conn: &Connection, league: &str, build: &serde_json::Value) -> Result<(), CoreError> {
    let required = |key: &str| build[key].as_str().filter(|value| !value.is_empty())
        .ok_or_else(|| CoreError::Message("В билде отсутствует профиль или класс.".to_owned()));
    let url = required("url")?;
    let class = required("character_class")?;
    conn.execute(
        "INSERT INTO craft_ninja_builds (league, url, class, build) VALUES (?1, ?2, ?3, ?4)
         ON CONFLICT(league, url) DO UPDATE SET class=excluded.class, build=excluded.build",
        params![league, url, class, serde_json::to_string(build)?],
    )?;
    Ok(())
}
