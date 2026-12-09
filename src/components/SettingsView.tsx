import { RefreshCw } from "lucide-react";
import type { AppSettings, MarketStatus } from "../lib/tauri";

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
    <div className="space-y-6">
      <section className="rounded-xl border border-[var(--scanner-border)] bg-[var(--scanner-surface)] p-6">
        <h3 className="text-base font-semibold text-[var(--scanner-ink)]">При запуске</h3>

        <div className="mt-4 grid gap-4 sm:grid-cols-2">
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
              className="rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-3 py-2 text-[var(--scanner-ink)] outline-none focus:border-[var(--scanner-accent)]"
            >
              {STARTUP_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </label>

          <label className="flex items-center justify-between gap-3 rounded-lg border border-[var(--scanner-border)] bg-[#171920]/70 px-4 py-3 text-sm cursor-pointer">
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

      <section className="rounded-xl border border-[var(--scanner-border)] bg-[var(--scanner-surface)] p-6">
        <h3 className="text-base font-semibold text-[var(--scanner-ink)]">Рыночные данные</h3>

        <div className="mt-4 space-y-3">
          <label className="flex items-center justify-between gap-3 rounded-lg border border-[var(--scanner-border)] bg-[#171920]/70 px-4 py-3 text-sm cursor-pointer">
            <div>
              <div className="text-[var(--scanner-ink)]">Автообновление GGG</div>
              <div className="text-xs text-[var(--scanner-muted)]">
                Пока PoeDirector открыт, он каждый час проверяет, появились ли новые цены.
              </div>
            </div>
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

          <label className="flex items-center justify-between gap-3 rounded-lg border border-[var(--scanner-border)] bg-[#171920]/70 px-4 py-3 text-sm cursor-pointer">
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

        <div className="flex flex-wrap items-center justify-between gap-4">
          <div>
            <div className="text-sm font-semibold text-[var(--scanner-ink)]">Состояние данных</div>
            <div className="text-xs text-[var(--scanner-muted)]">Лига · {league}</div>
          </div>
          <button
            type="button"
            onClick={onCheckNow}
            disabled={refreshing}
            className="inline-flex items-center gap-2 rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-4 py-2 text-sm font-medium text-[var(--scanner-ink)] transition-colors hover:border-[var(--scanner-accent)] hover:text-[var(--scanner-accent)] disabled:opacity-50 cursor-pointer"
          >
            <RefreshCw className={`h-4 w-4 ${refreshing ? "animate-spin" : ""}`} />
            <span>{refreshing ? "Проверяю..." : "Проверить сейчас"}</span>
          </button>
        </div>

        {feedback && (
          <div className="mt-4 rounded-lg border border-[var(--scanner-accent)]/40 bg-[#2a2620] px-4 py-2.5 text-sm text-[var(--scanner-accent)]">
            {feedback}
          </div>
        )}

        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          <div className="rounded-lg border border-[var(--scanner-border)] bg-[#171920]/60 p-3.5">
            <div className="text-xs text-[var(--scanner-muted)]">Цены за час, начавшийся в</div>
            <div className="mt-1 text-sm font-medium text-[var(--scanner-ink)]">
              {marketStatus?.latest_hour_label ?? "Нет данных"}
            </div>
          </div>
          <div className="rounded-lg border border-[var(--scanner-border)] bg-[#171920]/60 p-3.5">
            <div className="text-xs text-[var(--scanner-muted)]">Последняя проверка</div>
            <div className="mt-1 text-sm font-medium text-[var(--scanner-ink)]">
              {marketStatus?.last_checked_label ?? "Ещё не выполнялась"}
            </div>
          </div>
        </div>
      </section>
    </div>
  );
}
