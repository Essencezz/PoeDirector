import { useCallback, useEffect, useState } from "react";
import { ArrowLeftRight, BarChart3, Hammer, RefreshCw, Settings } from "lucide-react";
import { FlipView } from "./components/FlipView";
import { SettingsView } from "./components/SettingsView";
import {
  getAppInfo,
  getLeagues,
  getMarketStatus,
  getSettings,
  isTauriRuntime,
  refreshGggLatest,
  refreshLeagues,
  updateSettings,
  type AppInfo,
  type AppSettings,
  type LeagueCatalog,
  type MarketStatus,
} from "./lib/tauri";

type SectionId = "flip" | "market" | "craft" | "settings";

interface NavItem {
  id: SectionId;
  label: string;
  description: string;
  icon: typeof ArrowLeftRight;
}

const SECTIONS: NavItem[] = [
  {
    id: "flip",
    label: "Флип валюты",
    description: "Расчёт валютных маршрутов, лимитов золота и теоретических циклов.",
    icon: ArrowLeftRight,
  },
  {
    id: "market",
    label: "Обзор рынка",
    description: "История курсов GGG / poe.ninja и быстрый поиск предметов на Trade.",
    icon: BarChart3,
  },
  {
    id: "craft",
    label: "Калькулятор крафта",
    description: "Калькулятор шансов, весов модов и эталонные билды.",
    icon: Hammer,
  },
  {
    id: "settings",
    label: "Настройки",
    description: "Параметры запуска, автообновления рынка и локальной базы.",
    icon: Settings,
  },
];

function resolveInitialTab(settings: AppSettings): SectionId {
  const target = settings.startup === "last" ? settings.last_tab : settings.startup;
  if (target === "flip" || target === "market" || target === "craft" || target === "settings") {
    return target;
  }
  return "flip";
}

export default function App() {
  const [activeSection, setActiveSection] = useState<SectionId>("flip");
  const [settings, setSettings] = useState<AppSettings | null>(null);
  const [catalog, setCatalog] = useState<LeagueCatalog>({
    leagues: ["Standard", "Hardcore"],
    latest: "Standard",
    catalog: [],
  });
  const [selectedLeague, setSelectedLeague] = useState<string>(""); // empty = auto (latest)
  const [marketStatus, setMarketStatus] = useState<MarketStatus | null>(null);
  const [appInfo, setAppInfo] = useState<AppInfo | null>(null);
  const [refreshingGgg, setRefreshingGgg] = useState(false);
  const [refreshingLeagues, setRefreshingLeagues] = useState(false);
  const [refreshNonce, setRefreshNonce] = useState(0);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [errorText, setErrorText] = useState<string | null>(null);

  const effectiveLeague = selectedLeague || catalog.latest || "Standard";

  useEffect(() => {
    let cancelled = false;
    async function bootstrap() {
      try {
        const [info, loadedSettings, loadedCatalog] = await Promise.all([
          getAppInfo(),
          getSettings(),
          getLeagues(),
        ]);
        if (cancelled) return;
        setAppInfo(info);
        setSettings(loadedSettings);
        setCatalog(loadedCatalog);

        const initialTab = resolveInitialTab(loadedSettings);
        setActiveSection(initialTab);
        if (loadedSettings.remember_league && loadedSettings.last_league) {
          setSelectedLeague(loadedSettings.last_league);
        }
        if (loadedSettings.last_tab !== initialTab) {
          void updateSettings({ ...loadedSettings, last_tab: initialTab });
        }

        // Sync league catalog from poe.ninja in background
        refreshLeagues()
          .then((fresh) => {
            if (!cancelled) setCatalog(fresh);
          })
          .catch(() => {
            // Keep cached/fallback leagues silently
          });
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
  }, []);

  const loadStatus = useCallback(async (league: string) => {
    try {
      const status = await getMarketStatus(league);
      setMarketStatus(status);
    } catch (err: unknown) {
      setErrorText(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    if (!effectiveLeague) return;
    void loadStatus(effectiveLeague);
  }, [effectiveLeague, settings?.use_utc, loadStatus]);

  const handleSelectSection = (id: SectionId) => {
    setActiveSection(id);
    if (settings) {
      const next = { ...settings, last_tab: id };
      setSettings(next);
      void updateSettings(next);
    }
  };

  const handleLeagueChange = (value: string) => {
    setSelectedLeague(value);
    setFeedback(null);
    if (settings && settings.remember_league) {
      const next = { ...settings, last_league: value };
      setSettings(next);
      void updateSettings(next);
    }
  };

  const handleUpdateSettings = async (next: AppSettings) => {
    setSettings(next);
    try {
      const saved = await updateSettings(next);
      setSettings(saved);
    } catch (err: unknown) {
      setErrorText(err instanceof Error ? err.message : String(err));
    }
  };

  const handleRefreshGgg = async () => {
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

  const handleRefreshLeagues = async () => {
    setRefreshingLeagues(true);
    try {
      const fresh = await refreshLeagues();
      setCatalog(fresh);
    } catch (err: unknown) {
      setErrorText(err instanceof Error ? err.message : String(err));
    } finally {
      setRefreshingLeagues(false);
    }
  };

  const current = SECTIONS.find((s) => s.id === activeSection) ?? SECTIONS[0];
  const leagueOptions = Array.from(
    new Set([
      ...catalog.leagues,
      ...(selectedLeague ? [selectedLeague] : []),
    ])
  );

  return (
    <div className="min-h-screen bg-[var(--scanner-bg)] text-[var(--scanner-ink)] flex">
      {/* Sidebar */}
      <aside className="w-64 shrink-0 border-r border-[var(--scanner-border)] bg-[#1b1e25] flex flex-col justify-between p-4">
        <div className="space-y-4">
          <div className="flex items-center justify-between px-1">
            <div className="flex items-center gap-2">
              <span className="rounded border border-[#4a4141] bg-[#171920] px-2 py-0.5 text-[11px] font-semibold tracking-wider text-[var(--scanner-accent)] uppercase">
                PoE 2
              </span>
              <span className="text-base font-semibold tracking-tight">PoeDirector</span>
            </div>
          </div>

          {/* League Selector */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs text-[var(--scanner-muted)] px-1">
              <span>Лига</span>
              <button
                type="button"
                onClick={() => void handleRefreshLeagues()}
                disabled={refreshingLeagues}
                title="Обновить список лиг из poe.ninja"
                className="inline-flex items-center gap-1 hover:text-[var(--scanner-accent)] disabled:opacity-50 cursor-pointer"
              >
                <RefreshCw className={`h-3 w-3 ${refreshingLeagues ? "animate-spin" : ""}`} />
              </button>
            </div>
            <select
              value={selectedLeague}
              onChange={(e) => handleLeagueChange(e.target.value)}
              className="w-full rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-3 py-2 text-sm text-[var(--scanner-ink)] outline-none focus:border-[var(--scanner-accent)]"
            >
              <option value="">{catalog.latest} · авто</option>
              {leagueOptions.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </div>

          {/* Market Freshness */}
          <div className="rounded-xl border border-[var(--scanner-border)] bg-[#171920]/70 p-3 space-y-2.5">
            <div className="text-xs text-[var(--scanner-muted)]">
              {marketStatus?.freshness_label ?? "Загрузка статуса..."}
            </div>
            <button
              type="button"
              onClick={() => void handleRefreshGgg()}
              disabled={refreshingGgg}
              className="w-full inline-flex items-center justify-center gap-2 rounded-lg border border-[var(--scanner-border)] bg-[var(--scanner-surface)] px-3 py-1.5 text-sm font-medium text-[var(--scanner-ink)] transition-colors hover:border-[var(--scanner-accent)] hover:text-[var(--scanner-accent)] disabled:opacity-50 cursor-pointer"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${refreshingGgg ? "animate-spin" : ""}`} />
              <span>{refreshingGgg ? "Обновление..." : "Обновить"}</span>
            </button>
            {feedback && (
              <div className="text-xs text-[var(--scanner-accent)] leading-snug">{feedback}</div>
            )}
          </div>

          {/* Primary Navigation */}
          <nav className="space-y-1 pt-2 border-t border-[var(--scanner-border)]">
            {SECTIONS.filter((s) => s.id !== "settings").map((section) => {
              const Icon = section.icon;
              const isActive = section.id === activeSection;
              return (
                <button
                  key={section.id}
                  type="button"
                  onClick={() => handleSelectSection(section.id)}
                  className={`w-full flex items-center gap-2.5 rounded-lg border px-3 py-2 text-sm font-medium transition-colors cursor-pointer ${
                    isActive
                      ? "border-[var(--scanner-accent)] bg-[#2a2620] text-[var(--scanner-accent)]"
                      : "border-transparent text-[var(--scanner-muted)] hover:bg-[var(--scanner-surface)] hover:text-[var(--scanner-ink)]"
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{section.label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        {/* Footer Navigation & Info */}
        <div className="space-y-3 pt-4 border-t border-[var(--scanner-border)]">
          <button
            type="button"
            onClick={() => handleSelectSection("settings")}
            className={`w-full flex items-center gap-2.5 rounded-lg border px-3 py-2 text-sm font-medium transition-colors cursor-pointer ${
              activeSection === "settings"
                ? "border-[var(--scanner-accent)] bg-[#2a2620] text-[var(--scanner-accent)]"
                : "border-transparent text-[var(--scanner-muted)] hover:bg-[var(--scanner-surface)] hover:text-[var(--scanner-ink)]"
            }`}
          >
            <Settings className="h-4 w-4 shrink-0" />
            <span>Настройки</span>
          </button>

          <div className="px-2 text-[11px] text-[var(--scanner-muted)]">
            {appInfo ? (
              <span>
                v{appInfo.version} · {isTauriRuntime() ? appInfo.backend : "web preview"}
              </span>
            ) : (
              <span>Инициализация...</span>
            )}
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="border-b border-[var(--scanner-border)] bg-[#1d2028]/80 px-8 py-5">
          <div className="flex flex-wrap items-center justify-between gap-4">
            <div>
              <h1 className="text-2xl font-semibold tracking-tight text-[var(--scanner-ink)]">
                {current.label}
              </h1>
              <p className="mt-1 text-sm text-[var(--scanner-muted)]">{current.description}</p>
            </div>
            <span className="rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-3 py-1.5 text-xs text-[var(--scanner-muted)]">
              Лига: <strong className="text-[var(--scanner-ink)]">{effectiveLeague}</strong>
            </span>
          </div>
          {errorText && (
            <div className="mt-3 rounded-lg border border-red-500/40 bg-red-950/40 px-4 py-2 text-sm text-red-300">
              {errorText}
            </div>
          )}
        </header>

        <main className="flex-1 p-8 max-w-6xl w-full">
          {activeSection === "flip" ? (
            <FlipView league={effectiveLeague} refreshNonce={refreshNonce} />
          ) : activeSection === "settings" && settings ? (
            <SettingsView
              settings={settings}
              league={effectiveLeague}
              marketStatus={marketStatus}
              refreshing={refreshingGgg}
              feedback={feedback}
              onUpdateSettings={(next) => void handleUpdateSettings(next)}
              onCheckNow={() => void handleRefreshGgg()}
            />
          ) : (
            <div className="rounded-xl border border-[var(--scanner-border)] bg-[var(--scanner-surface)] p-6">
              <div className="text-sm text-[var(--scanner-muted)]">
                Раздел <strong className="text-[var(--scanner-ink)]">{current.label}</strong> готов к
                переносу из Python в <code className="text-[var(--scanner-accent)]">poe-core</code>.
                База SQLite, настройки, каталог лиг и загрузка часовых снимков GGG уже работают на
                Rust.
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}
