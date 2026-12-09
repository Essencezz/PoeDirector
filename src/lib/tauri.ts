import { invoke } from "@tauri-apps/api/core";

export interface AppInfo {
  name: string;
  version: string;
  backend: string;
}

export interface AppSettings {
  startup: string;
  last_tab: string;
  remember_league: boolean;
  last_league: string;
  auto_update: boolean;
  use_utc: boolean;
}

export interface LeagueEntry {
  id: string;
  name: string;
}

export interface LeagueCatalog {
  leagues: string[];
  latest: string;
  catalog: LeagueEntry[];
}

export interface MarketStatus {
  league: string;
  latest_hour: number | null;
  latest_hour_label: string;
  last_checked: number | null;
  last_checked_label: string;
  freshness_label: string;
}

export interface RefreshResult {
  message: string;
  status: MarketStatus;
}

declare global {
  interface Window {
    __TAURI_INTERNALS__?: unknown;
  }
}

export function isTauriRuntime(): boolean {
  return typeof window !== "undefined" && Boolean(window.__TAURI_INTERNALS__);
}

const DEFAULT_SETTINGS: AppSettings = {
  startup: "flip",
  last_tab: "flip",
  remember_league: true,
  last_league: "",
  auto_update: true,
  use_utc: false,
};

let browserPreviewSettings: AppSettings = { ...DEFAULT_SETTINGS };

export async function getAppInfo(): Promise<AppInfo> {
  if (!isTauriRuntime()) {
    return {
      name: "PoeDirector",
      version: "0.1.0",
      backend: "browser-preview",
    };
  }
  return invoke<AppInfo>("app_info");
}

export async function getSettings(): Promise<AppSettings> {
  if (!isTauriRuntime()) {
    return { ...browserPreviewSettings };
  }
  return invoke<AppSettings>("get_settings");
}

export async function updateSettings(settings: AppSettings): Promise<AppSettings> {
  if (!isTauriRuntime()) {
    browserPreviewSettings = { ...settings };
    return { ...browserPreviewSettings };
  }
  return invoke<AppSettings>("update_settings", { settings });
}

export async function getLeagues(): Promise<LeagueCatalog> {
  if (!isTauriRuntime()) {
    return {
      leagues: ["Standard", "Hardcore"],
      latest: "Standard",
      catalog: [],
    };
  }
  return invoke<LeagueCatalog>("get_leagues");
}

export async function refreshLeagues(): Promise<LeagueCatalog> {
  if (!isTauriRuntime()) {
    return getLeagues();
  }
  return invoke<LeagueCatalog>("refresh_leagues");
}

export async function getMarketStatus(league: string): Promise<MarketStatus> {
  if (!isTauriRuntime()) {
    return {
      league,
      latest_hour: null,
      latest_hour_label: "Нет данных",
      last_checked: null,
      last_checked_label: "Ещё не выполнялась",
      freshness_label: "Нет данных GGG (preview)",
    };
  }
  return invoke<MarketStatus>("get_market_status", { league });
}

export async function refreshGggLatest(league: string): Promise<RefreshResult> {
  if (!isTauriRuntime()) {
    const status = await getMarketStatus(league);
    return {
      message: "Обновление GGG доступно в окне Tauri.",
      status,
    };
  }
  return invoke<RefreshResult>("refresh_ggg_latest", { league });
}
