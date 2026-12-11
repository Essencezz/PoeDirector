import { AppUpdates } from "./components/AppUpdates";
import { MarketView } from "./components/MarketView";
import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeftRight, BarChart3, Bookmark, Hammer, ChevronsLeft, ChevronsRight, Compass, RefreshCw, Settings, X } from "lucide-react";
import { FeaturesView } from "./components/FeaturesView";
import { FlipView } from "./components/FlipView";
import { SettingsView } from "./components/SettingsView";
import { isSoloLeague, pastSoloLeagues, pastTradeLeagues } from "./lib/leagues";
import {
  getLeagues,
  getMarketStatus,
  getSettings,
  normalizeTheme,
  pollMarketHistory,
  refreshGggLatest,
  refreshLeagues,
  updateSettings,
  type AppSettings,
  type LeagueCatalog,
  type MarketStatus,
} from "./lib/tauri";

const CraftView = lazy(() => import("./components/CraftView").then(module => ({ default: module.CraftView })));
const TradeBookmarksView = lazy(() => import("./components/TradeBookmarksView").then(module => ({ default: module.TradeBookmarksView })));

const poedirectorIcon = new URL("./assets/poedirector-icon.png", import.meta.url).href;
const LEAGUE_REFRESH_MS = 15 * 60 * 1000;
const REFERENCE_REFRESH_MS = 3 * 60 * 60 * 1000;

type SectionId = "flip" | "market" | "craft" | "bookmarks" | "features" | "settings";

interface NavItem {
  id: SectionId;
  label: string;

  icon: typeof ArrowLeftRight;
}

const SETTINGS_SECTION: NavItem = { id: "settings", label: "Настройки", icon: Settings };

const SECTIONS: NavItem[] = [
  {
    id: "flip",
    label: "Флип валюты",
    icon: ArrowLeftRight,
  },
  {
    id: "market",
    label: "Обзор рынка",
    icon: BarChart3,
  },
  {
    id: "craft",
    label: "Калькулятор крафта",
    icon: Hammer,
  },
  {
    id: "bookmarks",
    label: "Закладки трейда",
    icon: Bookmark,
  },
  {
    id: "features",
    label: "Возможности программы",
    icon: Compass,
  },
  SETTINGS_SECTION,
];

function resolveInitialTab(settings: AppSettings): SectionId {
  const target = settings.startup === "last" ? settings.last_tab : settings.startup;
  return SECTIONS.find(section => section.id === target)?.id ?? "flip";
}

export default function App() {
  const [activeSection, setActiveSection] = useState<SectionId>("flip");
  const [visited, setVisited] = useState<Set<SectionId>>(() => new Set());
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [catalog, setCatalog] = useState<LeagueCatalog>({
    leagues: ["Standard", "Hardcore"],
    latest: "Standard",
    catalog: [],
  });
  const [selectedLeague, setSelectedLeague] = useState<string>(""); // empty = auto (latest)
  const [marketStatus, setMarketStatus] = useState<MarketStatus | null>(null);
  const [collapsed, setCollapsed] = useState(() => window.innerWidth < 768);
  const [refreshingGgg, setRefreshingGgg] = useState(false);

  const [marketPeriod, setMarketPeriod] = useState(24);
  const pollRunning = useRef(false);
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [referenceRevision, setReferenceRevision] = useState(0);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);

  const saveQueue = useRef<Promise<unknown>>(Promise.resolve());
  const saveRevision = useRef(0);
  const statusRevision = useRef(0);

  const persistSettings = useCallback((next: AppSettings) => {
    const revision = ++saveRevision.current;
    saveQueue.current = saveQueue.current.then(async () => {
      if (revision !== saveRevision.current) return;
      try {
        const saved = await updateSettings(next);
        if (revision === saveRevision.current) setSettings(saved);
      } catch (error) {
        if (revision === saveRevision.current) setErrorText(String(error));
      }
    });
  }, []);

  const isCraft = activeSection === "craft";
  const permanentLeagues = isCraft ? ["Standard"] : ["Standard", "Hardcore"];
  const seasonalLeagues = catalog.catalog.map(entry => entry.name).filter(name =>
    name !== "Standard" && name !== "Hardcore" && (isCraft || !isSoloLeague(name)));
  const activeLeagues = new Set([...seasonalLeagues, ...permanentLeagues]);
  const archivedLeagues = [...new Set([...pastTradeLeagues, ...(isCraft ? pastSoloLeagues : []), ...catalog.leagues])]
    .filter(name => !activeLeagues.has(name) && name !== "Hardcore" && (isCraft || !isSoloLeague(name)));
  const visibleLeague = activeLeagues.has(selectedLeague) || archivedLeagues.includes(selectedLeague) ? selectedLeague : "";
  const automaticLeague = seasonalLeagues.find(name => !isSoloLeague(name)) ?? "Standard";
  const effectiveLeague = visibleLeague || automaticLeague;
  const archived = archivedLeagues.includes(effectiveLeague);
  const hasLiveEconomy = !archived && !isSoloLeague(effectiveLeague);
  const activeTheme = normalizeTheme(settings?.theme);

  useEffect(() => {
    document.documentElement.dataset.theme = activeTheme;
  }, [activeTheme]);

  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        const [loadedSettings, loadedCatalog] = await Promise.all([
          getSettings(),
          getLeagues(),
        ]);
        if (cancelled) return;
        setSettings(loadedSettings);
        setCatalog(loadedCatalog);

        const initialTab = resolveInitialTab(loadedSettings);
        setActiveSection(initialTab);
        setVisited(new Set([initialTab]));
        if (loadedSettings.remember_league && loadedSettings.last_league) {
          setSelectedLeague(loadedSettings.last_league);
        }
        if (loadedSettings.last_tab !== initialTab) {
          persistSettings({ ...loadedSettings, last_tab: initialTab });
        }
      } catch (err: unknown) {
        if (!cancelled) {
          setErrorText(err instanceof Error ? err.message : String(err));
        }
      }
    }
    void bootstrap();
    return () => {
      cancelled = true;
    };
  }, [persistSettings]);

  const loadStatus = useCallback(async (league: string) => {
    const revision = ++statusRevision.current;
    try {
      const status = await getMarketStatus(league);
      if (revision === statusRevision.current) setMarketStatus(status);
    } catch (err: unknown) {
      if (revision === statusRevision.current) setErrorText(String(err));
    }
  }, []);

  const ready = settings !== null;
  useEffect(() => {
    let active = true;
    let timer: number | undefined;
    async function syncReferences() {
      try {
        const { refreshReferenceCatalog } = await import("./lib/ninja");
        if (active && await refreshReferenceCatalog() && active) {
          setReferenceRevision(value => value + 1);
        }
      } catch {
        // The craft screen can still use the bundled catalog.
      } finally {
        if (active) timer = window.setTimeout(syncReferences, REFERENCE_REFRESH_MS);
      }
    }
    void syncReferences();
    return () => { active = false; window.clearTimeout(timer); };
  }, []);

  useEffect(() => {
    if (!ready) return;
    let active = true;
    let timer: number | undefined;
    async function syncLeagues() {
      try {
        const fresh = await refreshLeagues();
        if (active) setCatalog(fresh);
      } catch {
        // Keep the last known list and retry independently of price updates.
      } finally {
        if (active) timer = window.setTimeout(syncLeagues, LEAGUE_REFRESH_MS);
      }
    }
    void syncLeagues();
    return () => { active = false; window.clearTimeout(timer); };
  }, [ready]);

  useEffect(() => {
    if (!ready || isSoloLeague(effectiveLeague)) return;
    void loadStatus(effectiveLeague);
  }, [effectiveLeague, ready, settings?.use_utc, loadStatus]);

  useEffect(() => {
    if (!settings?.auto_update || refreshingGgg || !hasLiveEconomy) return;
    let active = true;
    const hours = activeSection === "market" ? marketPeriod + 1 : activeSection === "flip" ? 5 : 3;
    async function poll() {
      if (pollRunning.current) return;
      pollRunning.current = true;
      try {
        if (await pollMarketHistory(effectiveLeague, hours) && active) {
          setRefreshNonce(current => current + 1);
          void loadStatus(effectiveLeague);
        }
      } catch {
        if (active) setErrorText("Не удалось обновить цены. Пока показываем последние сохранённые данные.");
      } finally {
        pollRunning.current = false;
      }
    }
    void poll();
    const timer = window.setInterval(() => void poll(), 15_000);
    return () => { active = false; window.clearInterval(timer); };
  }, [settings?.auto_update, refreshingGgg, activeSection, marketPeriod, effectiveLeague, hasLiveEconomy, loadStatus]);

  const handleSelectSection = (id: SectionId) => {
    if (id === activeSection || !settings) return;
    setVisited(current => current.has(id) ? current : new Set([...current, id]));
    setActiveSection(id);
    const next = { ...settings, last_tab: id };
    setSettings(next);
    persistSettings(next);
  };

  const handleLeagueChange = (value: string) => {
    setSelectedLeague(value);
    setFeedback(null);
    if (settings && settings.remember_league) {
      const next = { ...settings, last_league: value };
      setSettings(next);
      persistSettings(next);
    }
  };

  const handleUpdateSettings = (next: AppSettings) => {
    setSettings(next);
    persistSettings(next);
  };

  const handleRefreshGgg = async () => {
    if (!hasLiveEconomy) return;
    setRefreshingGgg(true);
    setFeedback(null);
    setErrorText(null);
    try {
      const result = await refreshGggLatest(effectiveLeague);
      setMarketStatus(result.status);
      setFeedback(result.message);
      setRefreshNonce((n) => n + 1);
    } catch (err: unknown) {
      setErrorText(err instanceof Error ? err.message : String(err));
    } finally {
      setRefreshingGgg(false);
    }
  };

  const current = SECTIONS.find((s) => s.id === activeSection) ?? SECTIONS[0];

  function navigationButton(section: NavItem) {
    const Icon = section.icon;
    return <button key={section.id} title={section.label} aria-label={section.label}
      aria-current={activeSection === section.id ? "page" : undefined}
      onClick={() => handleSelectSection(section.id)}>
      <Icon size={18} /><span>{section.label}</span>
    </button>;
  }

  return (
    <div data-theme={activeTheme} className={collapsed ? "director compact" : "director"}>
      <aside className="director-sidebar">
        <div className="sidebar-heading">
          <span className="sidebar-brand"><img src={poedirectorIcon} alt="" width={24} height={24} /><strong>PoeDirector</strong></span>
          <button onClick={() => setCollapsed(!collapsed)} aria-expanded={!collapsed}
            aria-label={collapsed ? "Развернуть панель" : "Свернуть панель"}>
            {collapsed ? <ChevronsRight size={20}/> : <ChevronsLeft size={20}/>}
          </button>
        </div>
        <div className="league-panel">
          <label htmlFor="league-choice">Лига</label>
          <span className="league-select">
            <select id="league-choice" value={visibleLeague} onChange={e => handleLeagueChange(e.target.value)}>
              <option value="">{automaticLeague} · авто</option>
              {seasonalLeagues.length > 0 && <optgroup label="Текущие сезоны">
                {seasonalLeagues.map(name => <option key={name}>{name}</option>)}
              </optgroup>}
              <optgroup label="Постоянные лиги">
                {permanentLeagues.map(name => <option key={name}>{name}</option>)}
              </optgroup>
              {archivedLeagues.length > 0 && <optgroup label="Предыдущие сезоны">
                {archivedLeagues.map(name => <option key={name}>{name}</option>)}
              </optgroup>}
            </select>
            {visibleLeague && <button type="button" aria-label="Выбирать лигу автоматически"
              onClick={() => handleLeagueChange("")}><X size={13} /></button>}
          </span>
        </div>
        <div className="market-freshness">
          <div className="market-freshness-status">{archived ? "Архив лиги" : hasLiveEconomy
            ? (marketStatus?.league === effectiveLeague ? marketStatus.freshness_label : "Загрузка статуса…") : "Лига без торговли"}</div>
          {hasLiveEconomy && <button disabled={refreshingGgg} onClick={handleRefreshGgg}>
            <RefreshCw size={16}/>{refreshingGgg ? "Обновление..." : "Обновить"}
          </button>}
          {feedback && <div className="market-freshness-feedback">{feedback}</div>}
        </div>
        <nav className="section-navigation">{SECTIONS.filter(s => s.id !== "settings").map(navigationButton)}</nav>
        <div className="navigation-footer">{navigationButton(SETTINGS_SECTION)}</div>
      </aside>
      <div className="director-main">
        <main className="director-content">
          <header className="scanner-heading" data-section={activeSection}><h1>{current.label}</h1></header>
          <AppUpdates settingsOpen={activeSection === "settings"} />
          {errorText && <div role="alert">{errorText}</div>}
          {visited.has("flip") && <div id="flip" hidden={activeSection !== "flip"}>
            {archived ? <p className="ported-info">Лига завершилась. Сохранённые цены доступны в <button
              onClick={() => handleSelectSection("market")}>обзоре рынка</button>.</p>
              : <FlipView key={effectiveLeague} league={effectiveLeague} refreshNonce={refreshNonce}
                utc={settings?.use_utc ?? false} active={activeSection === "flip"} />}
          </div>}
          {visited.has("settings") && settings && <div id="settings" hidden={activeSection !== "settings"}>
            <SettingsView settings={settings} league={effectiveLeague} marketStatus={marketStatus}
              refreshing={refreshingGgg} feedback={feedback}
              onUpdateSettings={handleUpdateSettings}
              onCheckNow={() => void handleRefreshGgg()} />
          </div>}
          {visited.has("market") && <div id="market" hidden={activeSection !== "market"}>
            <MarketView league={effectiveLeague} archived={archived} refreshNonce={refreshNonce} utc={settings?.use_utc ?? false}
              period={marketPeriod} setPeriod={setMarketPeriod} active={activeSection === "market"} />
          </div>}
          {visited.has("craft") && <div id="craft" hidden={activeSection !== "craft"}>
            <Suspense fallback={<p role="status">Загрузка калькулятора…</p>}>
              <CraftView league={effectiveLeague} refreshNonce={refreshNonce} referenceRevision={referenceRevision}
                active={activeSection === "craft"} />
            </Suspense>
          </div>}
          {visited.has("bookmarks") && <div id="bookmarks" hidden={activeSection !== "bookmarks"}>
            <Suspense fallback={<p role="status">Загрузка закладок…</p>}>
              <TradeBookmarksView league={effectiveLeague} canTrade={hasLiveEconomy} active={activeSection === "bookmarks"} />
            </Suspense>
          </div>}
          {activeSection === "features" && <FeaturesView onNavigate={handleSelectSection} />}
        </main>
      </div>
    </div>
  );
}
