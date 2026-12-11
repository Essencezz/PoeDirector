import { invoke } from "@tauri-apps/api/core";

export interface AppInfo {
  name: string;
  version: string;
  backend: string;
}

export const THEME_LABELS = {
  classic: "Классическая",
  signature: "Фирменная · золото и бирюза",
  parchment: "Пергамент · светлая",
  astral: "Астрал · индиго и сирень",
  grove: "Чаща · хвоя и мох",
} as const;

export function normalizeTheme(value: string | null | undefined): AppSettings["theme"] {
  if (value && value in THEME_LABELS) return value as AppSettings["theme"];
  return "classic";
}

export interface AppSettings {
  theme: keyof typeof THEME_LABELS;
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

export type FlipSortMode = "optimal" | "profit" | "margin" | "gold";

export interface FlipRequest {
  league: string;
  capital: number;
  base: string | null;
  max_steps: number;
  sort_mode: FlipSortMode;
  gold_budget: number | null;
  blacklist: string[] | null;
}

export interface CurrencyOption {
  id: string;
  name: string;
  icon: string | null;
}

export interface FlipStepDto {
  give_id: string;
  give_name: string;
  give_icon: string | null;
  get_id: string;
  get_name: string;
  get_icon: string | null;
  paid: number;
  received: number;
  rate: number;
  hourly_volume: number | null;
  price_change_pct: number | null;
  gold_cost: number | null;
  break_even_received: number | null;
  est_minutes: number | null;
}

export interface FlipRouteDto {
  index: number;
  spent: number;
  final_amount: number;
  profit: number;
  margin_pct: number;
  base_id: string;
  base_name: string;
  total_gold: number | null;
  gold_partial: boolean;
  risk_level: number;
  risk_label: string;
  stability_profitable: number;
  stability_checked: number;
  profit_per_10k_gold: number | null;
  est_minutes: number | null;
  profit_per_hour: number | null;
  steps: FlipStepDto[];
}

export interface FlipResponse {
  league: string;
  boundary: number;
  price_hour: number | null;
  has_market_data: boolean;
  currencies: CurrencyOption[];
  base: string;
  blacklist: string[];
  routes: FlipRouteDto[];
  recipes: RecipeDto[];
}

export interface RecipeItemDto {
  id: string;
  name: string;
  icon: string | null;
  qty: number;
  value: number | null;
  via: string | null;
}

export interface RecipeDto {
  id: string;
  name: string;
  icon: string | null;
  note: string;
  currency_id: string;
  currency_name: string;
  currency_icon: string | null;
  inputs: RecipeItemDto[];
  output: RecipeItemDto;
  available: boolean;
  cost: number | null;
  revenue: number | null;
  profit: number | null;
  margin_pct: number | null;
  gold_per_craft: number | null;
  max_crafts_per_hour: number | null;
  minutes_per_craft: number | null;
  profit_per_hour: number | null;
  stability_profitable: number;
  stability_checked: number;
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
  theme: "classic",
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
      version: "0.1.1",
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

export async function getFlipRoutes(request: FlipRequest): Promise<FlipResponse> {
  if (!isTauriRuntime()) {
    return {
      league: request.league,
      boundary: Math.floor(Date.now() / 3600000) * 3600,
      price_hour: null,
      has_market_data: false,
      currencies: [],
      base: request.base ?? "Metadata/Items/Currency/CurrencyAddModToRare",
      blacklist: request.blacklist ?? [],
      routes: [],
      recipes: [],
    };
  }
  return invoke<FlipResponse>("get_flip_routes", { request });
}

export async function saveFlipBlacklist(league: string, blacklist: string[]): Promise<void> {
  if (!isTauriRuntime()) {
    return;
  }
  return invoke<void>("save_flip_blacklist", { league, blacklist });
}

let previewFlipFavorites: string[] = [];

export async function getFlipFavorites(): Promise<string[]> {
  return isTauriRuntime() ? invoke("get_flip_favorites") : previewFlipFavorites;
}

export async function setFlipFavorite(currency: string, favorite: boolean): Promise<string[]> {
  if (isTauriRuntime()) return invoke("set_flip_favorite", { currency, favorite });
  previewFlipFavorites = previewFlipFavorites.filter(id => id !== currency);
  if (favorite) previewFlipFavorites.push(currency);
  return previewFlipFavorites;
}

export interface MarketCurrency {
  id: string;
  name: string;
  icon: string | null;
  points: [number, number][];
}

export interface MarketHistory {
  currencies: MarketCurrency[];
  favorites: string[];
  archive_end: number | null;
}

export function getMarketHistory(league: string, hours: number, archived = false): Promise<MarketHistory> {
  return isTauriRuntime()
    ? invoke("get_market_history", { league, hours, archived })
    : Promise.resolve({ currencies: [], favorites: [], archive_end: null });
}

export function saveMarketFavorites(favorites: string[]): Promise<void> {
  return invoke("save_market_favorites", { favorites });
}

export interface CraftItem {
  name: string;
  rarity: string;
  level: number | null;
  tier: number | null;
  blocked: boolean;
  item_class: string;
  affixes: string[];
}

export function parseCraftItem(text: string): Promise<[CraftItem, CraftPool[]]> {
  return invoke("parse_craft_item", { text });
}

export interface CraftModifier { id: string; name: string; side: string }
export interface CraftPool { name: string; modifiers: CraftModifier[]; matches: string[][] }
export interface CraftOutcome extends CraftModifier { tiers: [number, number | null][]; weight: number | null }
export interface CraftAction {
  name: string;
  rarity: string;
  chance: number | null;
  outcomes: CraftOutcome[];
}

export function getCraftActions(request: {
  pool: string;
  rarity: string;
  level: number;
  tier: number;
  mods: string[];
  tablet_limit: number;
}): Promise<CraftAction[]> {
  return invoke("get_craft_actions", { request });
}

export function getCraftPrices(league: string): Promise<Record<string, number>> {
  return invoke("get_craft_prices", { league });
}

export function pollMarketHistory(league: string, hours: number): Promise<boolean> {
  return isTauriRuntime() ? invoke("poll_market_history", { league, hours }) : Promise.resolve(false);
}

export interface RouteReplay { price_hour: number | null; quotes: [number, number][]; failure: string | null }

export function replayFlipRoute(league: string, pairs: [string, string][], amount: number): Promise<RouteReplay> {
  return invoke("replay_flip_route", { league, pairs, amount });
}
