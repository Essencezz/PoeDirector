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

async fn background<T: Send + 'static>(
    work: impl FnOnce() -> Result<T, String> + Send + 'static,
) -> Result<T, String> {
    tauri::async_runtime::spawn_blocking(work)
        .await
        .map_err(|error| error.to_string())?
}

#[tauri::command]
fn app_info() -> AppInfo {
    get_app_info()
}

#[tauri::command]
async fn get_settings(state: State<'_, AppState>) -> Result<AppSettings, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        load_settings(&conn).map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn update_settings(
    state: State<'_, AppState>,
    settings: AppSettings,
) -> Result<AppSettings, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        save_settings(&conn, &settings).map_err(|e| e.to_string())?;
        load_settings(&conn).map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn get_leagues(state: State<'_, AppState>) -> Result<LeagueCatalog, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        list_leagues(&conn).map_err(|e| e.to_string())
    })
    .await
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
async fn get_market_status(
    state: State<'_, AppState>,
    league: String,
) -> Result<MarketStatus, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        let use_utc = load_settings(&conn).map_err(|e| e.to_string())?.use_utc;
        core_get_market_status(&conn, &league, use_utc).map_err(|e| e.to_string())
    })
    .await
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
async fn get_flip_routes(
    state: State<'_, AppState>,
    request: FlipRequest,
) -> Result<FlipResponse, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        compute_flips(&conn, &request).map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn save_flip_blacklist(
    state: State<'_, AppState>,
    league: String,
    blacklist: Vec<String>,
) -> Result<(), String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        core_save_flip_blacklist(&conn, &league, &blacklist).map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn get_market_history(
    state: State<'_, AppState>,
    league: String,
    hours: i64,
    archived: bool,
) -> Result<poe_core::market::MarketHistory, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        poe_core::market::market_history(&conn, &league, hours, archived).map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn save_market_favorites(
    state: State<'_, AppState>,
    favorites: Vec<String>,
) -> Result<(), String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        let value = serde_json::to_string(&favorites).map_err(|e| e.to_string())?;
        poe_core::storage::save_preference(&conn, poe_core::market::FAVORITES_KEY, &value)
            .map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn get_flip_favorites(state: State<'_, AppState>) -> Result<Vec<String>, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        poe_core::flips::load_flip_favorites(&conn).map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn set_flip_favorite(
    state: State<'_, AppState>, currency: String, favorite: bool,
) -> Result<Vec<String>, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let mut conn = open_db(&db_path).map_err(|e| e.to_string())?;
        poe_core::flips::set_flip_favorite(&mut conn, &currency, favorite).map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn parse_craft_item(
    text: String,
) -> Result<
    (
        poe_core::craft::ItemSummary,
        Vec<poe_core::craft::CraftPool>,
    ),
    String,
> {
    background(move || {
        let item = poe_core::craft::parse_item_summary(&text).map_err(str::to_owned)?;
        let pools = if item.blocked {
            Vec::new()
        } else {
            poe_core::craft::craft_pools(&item)
        };
        Ok((item, pools))
    })
    .await
}

#[tauri::command]
async fn get_craft_actions(
    request: poe_core::craft::CraftRequest,
) -> Result<Vec<poe_core::craft::CraftAction>, String> {
    background(move || poe_core::craft::craft_actions(&request).map_err(str::to_owned)).await
}

#[tauri::command]
async fn get_trade_catalog(
    state: State<'_, AppState>,
    russian: bool,
    items: bool,
) -> Result<serde_json::Value, String> {
    let host = if russian {
        "ru.pathofexile.com"
    } else {
        "www.pathofexile.com"
    };
    let catalog = if items { "items" } else { "stats" };
    let url = format!("https://{host}/api/trade2/data/{catalog}");
    poe_core::sources::fetch_json(&state.db_path, &state.http, &url, "", 86400, false)
        .await
        .map(|(value, _)| value)
        .map_err(|error| error.to_string())
}

#[tauri::command]
async fn list_craft_builds(
    state: State<'_, AppState>,
    league: String,
    class: String,
) -> Result<Vec<serde_json::Value>, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        poe_core::storage::list_craft_builds(&conn, &league, &class).map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn save_craft_build(
    state: State<'_, AppState>,
    league: String,
    build: serde_json::Value,
) -> Result<(), String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        poe_core::storage::save_craft_build(&conn, &league, &build).map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn get_craft_prices(
    state: State<'_, AppState>,
    league: String,
) -> Result<std::collections::HashMap<String, f64>, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        poe_core::market::craft_prices(&conn, &league).map_err(|e| e.to_string())
    })
    .await
}

#[tauri::command]
async fn poll_market_history(
    state: State<'_, AppState>,
    league: String,
    hours: i64,
) -> Result<bool, String> {
    let settings = {
        let conn = open_db(&state.db_path).map_err(|e| e.to_string())?;
        load_settings(&conn).map_err(|e| e.to_string())?
    };
    if !settings.auto_update {
        return Ok(false);
    }
    poe_core::sources::poll_ggg_history(
        &state.db_path,
        &state.http,
        &league,
        hours,
        settings.use_utc,
    )
    .await
    .map_err(|e| e.to_string())
}

#[tauri::command]
async fn replay_flip_route(
    state: State<'_, AppState>,
    league: String,
    pairs: Vec<(String, String)>,
    amount: i64,
) -> Result<poe_core::flips::RouteReplay, String> {
    let db_path = state.db_path.clone();
    background(move || {
        let conn = open_db(&db_path).map_err(|e| e.to_string())?;
        poe_core::flips::latest_route_replay(&conn, &league, &pairs, amount)
            .map_err(|e| e.to_string())
    })
    .await
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            #[cfg(windows)]
            app.handle().plugin(tauri_plugin_updater::Builder::new().build())?;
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
            get_market_history,
            save_market_favorites,
            get_flip_favorites,
            set_flip_favorite,
            parse_craft_item,
            get_craft_actions,
            get_trade_catalog,
            list_craft_builds,
            save_craft_build,
            get_craft_prices,
            poll_market_history,
            refresh_ggg_latest,
            get_flip_routes,
            replay_flip_route,
            save_flip_blacklist,
        ])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
