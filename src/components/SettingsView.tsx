import { RefreshCw } from "lucide-react";
import { normalizeTheme, THEME_LABELS, type AppSettings, type MarketStatus } from "../lib/tauri";

interface SettingsViewProps {
  settings: AppSettings;
  league: string;
  marketStatus: MarketStatus | null;
  refreshing: boolean;
  feedback: string | null;
  onUpdateSettings: (next: AppSettings) => void;
  onCheckNow: () => void;
}

const STARTUP_OPTIONS = [
  { value: "flip", label: "Флип валюты" },
  { value: "market", label: "Обзор рынка" },
  { value: "craft", label: "Калькулятор крафта" },
  { value: "bookmarks", label: "Закладки трейда" },
  { value: "features", label: "Возможности программы" },
  { value: "last", label: "Последняя открытая" },
];

export function SettingsView({
  settings,
  league,
  marketStatus,
  refreshing,
  feedback,
  onUpdateSettings,
  onCheckNow,
}: SettingsViewProps) {
  return (
    <div className="space-y-4">
      <section className="settings-launch border">
        <h3 className="text-2xl font-bold text-[var(--scanner-ink)]">Оформление</h3>
        <label className="mt-4 flex max-w-md flex-col gap-1.5 text-sm">
          <span className="text-[var(--scanner-muted)]">Тема приложения</span>
          <select id="appearance-theme" value={normalizeTheme(settings.theme)}
            onChange={event => onUpdateSettings({ ...settings, theme: event.target.value as AppSettings["theme"] })}
            className="rounded-lg border border-[var(--scanner-border)] bg-[var(--theme-control,#252932)] px-3 py-2 text-[var(--scanner-ink)] outline-none focus:border-[var(--scanner-accent)]">
            {Object.entries(THEME_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </label>
      </section>
      <section className="settings-launch border">
        <h3 className="text-2xl font-bold text-[var(--scanner-ink)]">При запуске</h3>

        <div className="mt-4 grid gap-4">
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="text-[var(--scanner-muted)]">Стартовая вкладка</span>
            <select
              value={settings.startup}
              onChange={(e) =>
                onUpdateSettings({
                  ...settings,
                  startup: e.target.value,
                })
              }
              className="max-w-md rounded-lg border border-[var(--scanner-border)] bg-[var(--theme-control,#252932)] px-3 py-2 text-[var(--scanner-ink)] outline-none focus:border-[var(--scanner-accent)]"
            >
              {STARTUP_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>

          <label className="flex items-center justify-between gap-3 settings-toggle text-sm cursor-pointer">
            <span className="text-[var(--scanner-ink)]">Запоминать последнюю лигу</span>
            <input
              type="checkbox"
              checked={settings.remember_league}
              onChange={(e) =>
                onUpdateSettings({
                  ...settings,
                  remember_league: e.target.checked,
                  last_league: e.target.checked ? settings.last_league : "",
                })
              }
              className="h-4 w-4 accent-[var(--scanner-accent)] cursor-pointer"
            />
          </label>
        </div>
      </section>

      <section className="settings-market border">
        <h3 className="text-2xl font-bold text-[var(--scanner-ink)]">Рыночные данные</h3>

        <div className="mt-4 space-y-5">
          <label className="flex items-center justify-between gap-3 settings-toggle text-sm cursor-pointer">
            <span>Автообновление GGG</span>
            <input
              type="checkbox"
              checked={settings.auto_update}
              onChange={(e) =>
                onUpdateSettings({
                  ...settings,
                  auto_update: e.target.checked,
                })
              }
              className="h-4 w-4 shrink-0 accent-[var(--scanner-accent)] cursor-pointer"
            />
          </label>
          <p className="text-sm text-[var(--scanner-muted)]">Пока PoeDirector открыт, он каждый час проверяет, появились ли новые цены.</p>

          <label className="flex items-center justify-between gap-3 settings-toggle text-sm cursor-pointer">
            <span className="text-[var(--scanner-ink)]">Показывать время в UTC</span>
            <input
              type="checkbox"
              checked={settings.use_utc}
              onChange={(e) =>
                onUpdateSettings({
                  ...settings,
                  use_utc: e.target.checked,
                })
              }
              className="h-4 w-4 shrink-0 accent-[var(--scanner-accent)] cursor-pointer"
            />
          </label>
        </div>

        <div className="my-5 border-t border-[var(--scanner-border)]" />

        <div className="settings-data-status grid items-center gap-4 sm:grid-cols-[2fr_1fr]">
          <div>
            <div className="text-sm font-semibold text-[var(--scanner-ink)]">Состояние данных</div>
            <div className="text-sm text-[var(--scanner-muted)]">Лига · {league}</div>
          </div>
          <button
            type="button"
            onClick={onCheckNow}
            disabled={refreshing}
            className="inline-flex justify-center items-center gap-2 rounded-lg border border-[var(--scanner-border)] bg-[var(--theme-control,#171920)] px-4 py-2 text-sm font-medium text-[var(--scanner-ink)] transition-colors hover:border-[var(--scanner-accent)] hover:text-[var(--scanner-accent)] disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
            <span>{refreshing ? "Проверяю..." : "Проверить сейчас"}</span>
          </button>
        </div>

        {feedback && (
          <div className="mt-4 rounded-lg border border-[var(--scanner-accent)]/40 bg-[var(--theme-tint,#2a2620)] px-4 py-2.5 text-sm text-[var(--scanner-accent)]">
            {feedback}
          </div>
        )}

        <div className="settings-data-times mt-4 grid gap-4 sm:grid-cols-2">
          <div>
            <div className="text-sm text-[var(--scanner-muted)]">Цены за час, начавшийся в</div>
            <div className="mt-4 text-base text-[var(--scanner-ink)]">
              {marketStatus?.latest_hour_label ?? "Нет данных"}
            </div>
          </div>
          <div>
            <div className="text-sm text-[var(--scanner-muted)]">Последняя проверка</div>
            <div className="mt-4 text-base text-[var(--scanner-ink)]">
              {marketStatus?.last_checked_label ?? "Ещё не выполнялась"}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
