import { useEffect, useState } from "react";
import { ArrowLeftRight, BarChart3, Hammer, Settings } from "lucide-react";
import { getAppInfo, isTauriRuntime, type AppInfo } from "./lib/tauri";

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
    label: "Флип",
    description: "Расчёт валютных маршрутов, лимитов золота и теоретических циклов.",
    icon: ArrowLeftRight,
  },
  {
    id: "market",
    label: "Рынок",
    description: "История курсов GGG / poe.ninja и быстрый поиск предметов на Trade.",
    icon: BarChart3,
  },
  {
    id: "craft",
    label: "Крафт",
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

export default function App() {
  const [activeSection, setActiveSection] = useState<SectionId>("flip");
  const [league, setLeague] = useState<string>("Standard");
  const [appInfo, setAppInfo] = useState<AppInfo | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    getAppInfo()
      .then((info) => {
        if (!cancelled) setAppInfo(info);
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setStatusError(err instanceof Error ? err.message : String(err));
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const current = SECTIONS.find((s) => s.id === activeSection) ?? SECTIONS[0];

  return (
    <div className="min-h-screen bg-[var(--scanner-bg)] text-[var(--scanner-ink)] flex flex-col">
      <header className="border-b border-[var(--scanner-border)] bg-[var(--scanner-surface)]/90 px-6 py-4">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="rounded-md border border-[#4a4141] bg-[#1d2028] px-2.5 py-1 text-xs font-semibold tracking-wider text-[var(--scanner-accent)] uppercase">
              PoE 2
            </span>
            <h1 className="text-xl font-semibold tracking-tight">PoeDirector</h1>
          </div>

          <div className="flex items-center gap-4 text-sm">
            <label className="flex items-center gap-2 text-[var(--scanner-muted)]">
              <span>Лига</span>
              <select
                value={league}
                onChange={(e) => setLeague(e.target.value)}
                className="rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-3 py-1.5 text-[var(--scanner-ink)] outline-none focus:border-[var(--scanner-accent)]"
              >
                <option value="Standard">Standard</option>
                <option value="Hardcore">Hardcore</option>
              </select>
            </label>

            <div className="rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-3 py-1.5 text-xs text-[var(--scanner-muted)]">
              {statusError ? (
                <span className="text-red-400">Ошибка IPC: {statusError}</span>
              ) : appInfo ? (
                <span>
                  {appInfo.name} v{appInfo.version} ·{" "}
                  <span className="text-[var(--scanner-accent)]">
                    {isTauriRuntime() ? appInfo.backend : "web preview"}
                  </span>
                </span>
              ) : (
                <span>Подключение...</span>
              )}
            </div>
          </div>
        </div>
      </header>

      <div className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-6 px-6 py-6">
        <nav className="flex flex-wrap gap-2 border-b border-[var(--scanner-border)] pb-4">
          {SECTIONS.map((section) => {
            const Icon = section.icon;
            const isActive = section.id === activeSection;
            return (
              <button
                key={section.id}
                type="button"
                onClick={() => setActiveSection(section.id)}
                className={`inline-flex items-center gap-2 rounded-lg border px-4 py-2 text-sm font-medium transition-colors cursor-pointer ${
                  isActive
                    ? "border-[var(--scanner-accent)] bg-[#2a2620] text-[var(--scanner-accent)]"
                    : "border-[var(--scanner-border)] bg-[var(--scanner-surface)] text-[var(--scanner-muted)] hover:border-[#525866] hover:text-[var(--scanner-ink)]"
                }`}
              >
                <Icon className="h-4 w-4" />
                <span>{section.label}</span>
              </button>
            );
          })}
        </nav>

        <main className="rounded-xl border border-[var(--scanner-border)] bg-[var(--scanner-surface)] p-6">
          <div className="flex items-center justify-between gap-4 border-b border-[var(--scanner-border)] pb-4">
            <div>
              <h2 className="text-lg font-semibold text-[var(--scanner-ink)]">{current.label}</h2>
              <p className="mt-1 text-sm text-[var(--scanner-muted)]">{current.description}</p>
            </div>
            <span className="rounded-md bg-[#171920] px-2.5 py-1 text-xs text-[var(--scanner-muted)]">
              Лига: {league}
            </span>
          </div>

          <div className="mt-6 rounded-lg border border-dashed border-[var(--scanner-border)] bg-[#171920]/60 p-6 text-sm text-[var(--scanner-muted)]">
            Каркас Tauri v2 + React + TypeScript готов. Следующий шаг — поэтапный перенос модулей из Python в{" "}
            <code className="text-[var(--scanner-accent)]">poe-core</code> (storage, sources, flips, craft) и подключение UI.
          </div>
        </main>
      </div>
    </div>
  );
}
