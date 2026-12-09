use std::path::PathBuf;

use poe_core::flips::{
    compute_flips, save_flip_blacklist as core_save_flip_blacklist, FlipRequest, FlipResponse,
};
use poe_core::sources::{
    build_http_client, check_latest_ggg, get_market_status as core_get_market_status,
    refresh_league_catalog, MarketStatus, RefreshResult,
};
use poe_core::storage::{
    list_leagues, load_settings, open_db, save_settings, AppSettings, LeagueCatalog,
};
use poe_core::{get_app_info, AppInfo, HttpClient};
use tauri::{Manager, State};

struct AppState {
    db_path: PathBuf,
    http: HttpClient,
}

fn resolve_db_path(app: &tauri::App) -> Result<PathBuf, String> {
    if cfg!(target_os = "windows") {
        if let Ok(local_app_data) = std::env::var("LOCALAPPDATA") {
            let dir = PathBuf::from(local_app_data).join("PoeDirector");
            return Ok(dir.join("market.sqlite3"));
        }
    }
    let dir = app
        .path()
        .app_local_data_dir()
        .map_err(|e| format!("Не удалось определить каталог данных: {e}"))?;
    Ok(dir.join("market.sqlite3"))
}

#[tauri::command]
fn app_info() -> AppInfo {
    get_app_info()
}

#[tauri::command]
fn get_settings(state: State<'_, AppState>) -> Result<AppSettings, String> {
    let conn = open_db(&state.db_path).map_err(|e| e.to_string())?;
    load_settings(&conn).map_err(|e| e.to_string())
}

#[tauri::command]
fn update_settings(state: State<'_, AppState>, settings: AppSettings) -> Result<AppSettings, String> {
    let conn = open_db(&state.db_path).map_err(|e| e.to_string())?;
    save_settings(&conn, &settings).map_err(|e| e.to_string())?;
    load_settings(&conn).map_err(|e| e.to_string())
}

#[tauri::command]
fn get_leagues(state: State<'_, AppState>) -> Result<LeagueCatalog, String> {
    let conn = open_db(&state.db_path).map_err(|e| e.to_string())?;
    list_leagues(&conn).map_err(|e| e.to_string())
}

#[tauri::command]
async fn refresh_leagues(state: State<'_, AppState>) -> Result<LeagueCatalog, String> {
    let use_utc = {
        let conn = open_db(&state.db_path).map_err(|e| e.to_string())?;
        load_settings(&conn).map_err(|e| e.to_string())?.use_utc
    };
    refresh_league_catalog(&state.db_path, &state.http, use_utc)
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn get_market_status(state: State<'_, AppState>, league: String) -> Result<MarketStatus, String> {
    let conn = open_db(&state.db_path).map_err(|e| e.to_string())?;
    let use_utc = load_settings(&conn).map_err(|e| e.to_string())?.use_utc;
    core_get_market_status(&conn, &league, use_utc).map_err(|e| e.to_string())
}

#[tauri::command]
async fn refresh_ggg_latest(
    state: State<'_, AppState>,
    league: String,
) -> Result<RefreshResult, String> {
    let use_utc = {
        let conn = open_db(&state.db_path).map_err(|e| e.to_string())?;
        load_settings(&conn).map_err(|e| e.to_string())?.use_utc
    };
    check_latest_ggg(&state.db_path, &state.http, &league, use_utc)
        .await
        .map_err(|e| e.to_string())
}

#[tauri::command]
fn get_flip_routes(state: State<'_, AppState>, request: FlipRequest) -> Result<FlipResponse, String> {
    let conn = open_db(&state.db_path).map_err(|e| e.to_string())?;
    compute_flips(&conn, &request).map_err(|e| e.to_string())
}

#[tauri::command]
fn save_flip_blacklist(
    state: State<'_, AppState>,
    league: String,
    blacklist: Vec<String>,
) -> Result<(), String> {
    let conn = open_db(&state.db_path).map_err(|e| e.to_string())?;
    core_save_flip_blacklist(&conn, &league, &blacklist).map_err(|e| e.to_string())
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .setup(|app| {
            let db_path = resolve_db_path(app)?;
            open_db(&db_path).map_err(|e| e.to_string())?;
            let http = build_http_client().map_err(|e| e.to_string())?;
            app.manage(AppState { db_path, http });
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            app_info,
            get_settings,
            update_settings,
            get_leagues,
            refresh_leagues,
            get_market_status,
            refresh_ggg_latest,
            get_flip_routes,
            save_flip_blacklist,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
