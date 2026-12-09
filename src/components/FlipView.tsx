import { useEffect, useMemo, useState } from "react";
import {
  ArrowRight,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Coins,
  Navigation,
  X,
} from "lucide-react";
import {
  getFlipRoutes,
  saveFlipBlacklist,
  type CurrencyOption,
  type FlipResponse,
  type FlipRouteDto,
  type FlipSortMode,
} from "../lib/tauri";

interface FlipViewProps {
  league: string;
  refreshNonce: number;
}

const STEP_OPTIONS = [2, 3, 4, 5] as const;

const SORT_OPTIONS: { value: FlipSortMode; label: string }[] = [
  { value: "optimal", label: "Оптимальный" },
  { value: "profit", label: "По прибыли" },
  { value: "margin", label: "По марже %" },
  { value: "gold", label: "На 10 000 золота" },
];

function formatNumber(n: number): string {
  return n.toLocaleString("ru-RU");
}

function riskBadgeClass(level: number): string {
  switch (level) {
    case 0:
      return "border-emerald-500/40 bg-emerald-950/40 text-emerald-300";
    case 1:
      return "border-sky-500/40 bg-sky-950/40 text-sky-300";
    case 2:
      return "border-amber-500/40 bg-amber-950/40 text-amber-300";
    default:
      return "border-rose-500/40 bg-rose-950/40 text-rose-300";
  }
}

export function FlipView({ league, refreshNonce }: FlipViewProps) {
  const [capitalInput, setCapitalInput] = useState<string>("100");
  const [goldInput, setGoldInput] = useState<string>("");
  const [selectedBase, setSelectedBase] = useState<string | null>(null);
  const [maxSteps, setMaxSteps] = useState<number>(5);
  const [sortMode, setSortMode] = useState<FlipSortMode>("optimal");
  const [blacklist, setBlacklist] = useState<string[] | null>(null);
  const [blacklistQuery, setBlacklistQuery] = useState<string>("");
  const [data, setData] = useState<FlipResponse | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [errorText, setErrorText] = useState<string | null>(null);
  const [expandedIndex, setExpandedIndex] = useState<number | null>(0);
  const [followRoute, setFollowRoute] = useState<FlipRouteDto | null>(null);
  const [followStep, setFollowStep] = useState<number>(0);

  // Reset per-league selections when league changes
  useEffect(() => {
    setSelectedBase(null);
    setBlacklist(null);
    setFollowRoute(null);
    setFollowStep(0);
  }, [league]);

  const capital = Math.max(1, parseInt(capitalInput, 10) || 100);
  const goldBudget = goldInput.trim() === "" ? null : Math.max(0, parseInt(goldInput, 10) || 0);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setErrorText(null);
    getFlipRoutes({
      league,
      capital,
      base: selectedBase,
      max_steps: maxSteps,
      sort_mode: sortMode,
      gold_budget: goldBudget,
      blacklist,
    })
      .then((res) => {
        if (cancelled) return;
        setData(res);
        if (selectedBase === null && res.base) {
          setSelectedBase(res.base);
        }
        if (blacklist === null) {
          setBlacklist(res.blacklist);
        }
      })
      .catch((err: unknown) => {
        if (!cancelled) {
          setErrorText(err instanceof Error ? err.message : String(err));
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [league, capital, selectedBase, maxSteps, sortMode, goldBudget, blacklist, refreshNonce]);

  const currencies = data?.currencies ?? [];
  const activeBase = selectedBase ?? data?.base ?? "";
  const activeBlacklist = blacklist ?? data?.blacklist ?? [];

  const blacklistSet = useMemo(() => new Set(activeBlacklist), [activeBlacklist]);

  const availableToExclude = useMemo(() => {
    const q = blacklistQuery.trim().toLowerCase();
    return currencies
      .filter((c) => c.id !== activeBase && !blacklistSet.has(c.id))
      .filter((c) => !q || c.name.toLowerCase().includes(q) || c.id.toLowerCase().includes(q))
      .slice(0, 12);
  }, [currencies, activeBase, blacklistSet, blacklistQuery]);

  const currencyMap = useMemo(() => {
    const m = new Map<string, CurrencyOption>();
    for (const c of currencies) m.set(c.id, c);
    return m;
  }, [currencies]);

  const handleBlacklistUpdate = (next: string[]) => {
    setBlacklist(next);
    void saveFlipBlacklist(league, next);
  };

  const handleToggleFollow = (route: FlipRouteDto) => {
    setFollowRoute(route);
    setFollowStep(0);
  };

  if (errorText) {
    return (
      <div className="rounded-xl border border-red-500/40 bg-red-950/40 p-5 text-sm text-red-300">
        {errorText}
      </div>
    );
  }

  if (data && !data.has_market_data && !followRoute) {
    return (
      <div className="rounded-xl border border-[var(--scanner-border)] bg-[var(--scanner-surface)] p-6 text-sm text-[var(--scanner-muted)]">
        Для лиги <strong className="text-[var(--scanner-ink)]">{league}</strong> пока нет цен.
        Нажмите «Обновить» в боковой панели или дождитесь автоматической загрузки.
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {/* Follow Mode Banner */}
      {followRoute && (
        <section className="rounded-xl border border-[var(--scanner-accent)] bg-[#242019] p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <div className="text-xs font-semibold uppercase tracking-wider text-[var(--scanner-accent)]">
                Следование маршруту · Шаг {followStep + 1} из {followRoute.steps.length}
              </div>
              <div className="mt-1 text-base font-semibold text-[var(--scanner-ink)]">
                {formatNumber(followRoute.spent)} → {formatNumber(followRoute.final_amount)}{" "}
                {followRoute.base_name} ({followRoute.margin_pct >= 0 ? "+" : ""}
                {followRoute.margin_pct.toFixed(1)}%)
              </div>
            </div>
            <button
              type="button"
              onClick={() => setFollowRoute(null)}
              className="rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-3 py-1.5 text-xs font-medium text-[var(--scanner-muted)] hover:text-[var(--scanner-ink)] cursor-pointer"
            >
              Завершить следование
            </button>
          </div>

          {followRoute.steps[followStep] && (() => {
            const st = followRoute.steps[followStep];
            return (
              <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-[var(--scanner-border)] bg-[#171920]/80 p-4">
                <div className="flex items-center gap-4">
                  <div className="flex items-center gap-2">
                    {st.give_icon && (
                      <img src={st.give_icon} alt="" className="h-8 w-8 object-contain" />
                    )}
                    <div>
                      <div className="text-xs text-[var(--scanner-muted)]">Отдать</div>
                      <div className="text-base font-semibold text-[var(--scanner-ink)]">
                        {formatNumber(st.paid)} × {st.give_name}
                      </div>
                    </div>
                  </div>
                  <ArrowRight className="h-5 w-5 text-[var(--scanner-accent)]" />
                  <div className="flex items-center gap-2">
                    {st.get_icon && (
                      <img src={st.get_icon} alt="" className="h-8 w-8 object-contain" />
                    )}
                    <div>
                      <div className="text-xs text-[var(--scanner-muted)]">Получить</div>
                      <div className="text-base font-semibold text-emerald-300">
                        {formatNumber(st.received)} × {st.get_name}
                      </div>
                    </div>
                  </div>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={followStep === 0}
                    onClick={() => setFollowStep((s) => Math.max(0, s - 1))}
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--scanner-border)] bg-[var(--scanner-surface)] px-3 py-1.5 text-xs font-medium disabled:opacity-40 cursor-pointer"
                  >
                    <ChevronLeft className="h-4 w-4" />
                    Назад
                  </button>
                  <button
                    type="button"
                    disabled={followStep >= followRoute.steps.length - 1}
                    onClick={() =>
                      setFollowStep((s) => Math.min(followRoute.steps.length - 1, s + 1))
                    }
                    className="inline-flex items-center gap-1 rounded-lg border border-[var(--scanner-accent)] bg-[#2a2620] px-3 py-1.5 text-xs font-medium text-[var(--scanner-accent)] disabled:opacity-40 cursor-pointer"
                  >
                    Далее
                    <ChevronRight className="h-4 w-4" />
                  </button>
                </div>
              </div>
            );
          })()}
        </section>
      )}

      {/* Filters Panel */}
      <section className="rounded-xl border border-[var(--scanner-border)] bg-[var(--scanner-surface)] p-5 space-y-4">
        <div className="grid gap-4 md:grid-cols-3">
          <label className="flex flex-col gap-1.5 text-sm">
            <span className="text-[var(--scanner-muted)]">Стартовый капитал в валюте</span>
            <input
              type="number"
              min={1}
              step={1}
              value={capitalInput}
              onChange={(e) => setCapitalInput(e.target.value)}
              className="rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-3 py-2 text-[var(--scanner-ink)] outline-none focus:border-[var(--scanner-accent)]"
            />
          </label>

          <label className="flex flex-col gap-1.5 text-sm">
            <span className="text-[var(--scanner-muted)]">Конечная валюта расчёта</span>
            <select
              value={activeBase}
              onChange={(e) => setSelectedBase(e.target.value)}
              className="rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-3 py-2 text-[var(--scanner-ink)] outline-none focus:border-[var(--scanner-accent)]"
            >
              {currencies.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.name}
                </option>
              ))}
            </select>
          </label>

          <label className="flex flex-col gap-1.5 text-sm">
            <span className="text-[var(--scanner-muted)]">Максимальное количество золота</span>
            <input
              type="number"
              min={0}
              step={1000}
              placeholder="Без лимита"
              value={goldInput}
              onChange={(e) => setGoldInput(e.target.value)}
              className="rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-3 py-2 text-[var(--scanner-ink)] placeholder:text-[var(--scanner-muted)]/60 outline-none focus:border-[var(--scanner-accent)]"
            />
          </label>
        </div>

        {/* Blacklist */}
        <div className="space-y-2">
          <div className="text-sm text-[var(--scanner-muted)]">Исключённые сферы</div>
          {activeBlacklist.length > 0 && (
            <div className="flex flex-wrap gap-2">
              {activeBlacklist.map((id) => {
                const c = currencyMap.get(id);
                return (
                  <span
                    key={id}
                    className="inline-flex items-center gap-1.5 rounded-full border border-[var(--scanner-border)] bg-[#171920] px-2.5 py-1 text-xs text-[var(--scanner-ink)]"
                  >
                    {c?.icon && <img src={c.icon} alt="" className="h-4 w-4 object-contain" />}
                    <span>{c?.name ?? id}</span>
                    <button
                      type="button"
                      onClick={() =>
                        handleBlacklistUpdate(activeBlacklist.filter((item) => item !== id))
                      }
                      className="text-[var(--scanner-muted)] hover:text-red-400 cursor-pointer"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  </span>
                );
              })}
            </div>
          )}
          <div className="relative">
            <input
              type="text"
              value={blacklistQuery}
              onChange={(e) => setBlacklistQuery(e.target.value)}
              placeholder="Поиск валюты для исключения..."
              className="w-full rounded-lg border border-[var(--scanner-border)] bg-[#171920] px-3 py-1.5 text-sm text-[var(--scanner-ink)] placeholder:text-[var(--scanner-muted)]/60 outline-none focus:border-[var(--scanner-accent)]"
            />
            {blacklistQuery.trim() !== "" && availableToExclude.length > 0 && (
              <div className="mt-1 flex flex-wrap gap-1.5 rounded-lg border border-[var(--scanner-border)] bg-[#171920] p-2">
                {availableToExclude.map((c) => (
                  <button
                    key={c.id}
                    type="button"
                    onClick={() => {
                      handleBlacklistUpdate([...activeBlacklist, c.id]);
                      setBlacklistQuery("");
                    }}
                    className="inline-flex items-center gap-1.5 rounded-md border border-[var(--scanner-border)] bg-[var(--scanner-surface)] px-2.5 py-1 text-xs text-[var(--scanner-ink)] hover:border-[var(--scanner-accent)] cursor-pointer"
                  >
                    {c.icon && <img src={c.icon} alt="" className="h-4 w-4 object-contain" />}
                    <span>{c.name}</span>
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>

        {/* Steps + Sort */}
        <div className="grid gap-4 md:grid-cols-2 pt-1">
          <div className="space-y-1.5">
            <div className="text-sm text-[var(--scanner-muted)]">Максимальное количество шагов</div>
            <div className="flex gap-1.5">
              {STEP_OPTIONS.map((step) => (
                <button
                  key={step}
                  type="button"
                  onClick={() => setMaxSteps(step)}
                  className={`flex-1 rounded-lg border px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer ${
                    maxSteps === step
                      ? "border-[var(--scanner-accent)] bg-[#2a2620] text-[var(--scanner-accent)]"
                      : "border-[var(--scanner-border)] bg-[#171920] text-[var(--scanner-muted)] hover:text-[var(--scanner-ink)]"
                  }`}
                >
                  {step}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="text-sm text-[var(--scanner-muted)]">Сортировка</div>
            <div className="flex flex-wrap gap-1.5">
              {SORT_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setSortMode(opt.value)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors cursor-pointer ${
                    sortMode === opt.value
                      ? "border-[var(--scanner-accent)] bg-[#2a2620] text-[var(--scanner-accent)]"
                      : "border-[var(--scanner-border)] bg-[#171920] text-[var(--scanner-muted)] hover:text-[var(--scanner-ink)]"
                  }`}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>

      {/* Routes List */}
      <section className="space-y-3">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-semibold text-[var(--scanner-ink)]">
            Варианты маршрутов {data ? `(${data.routes.length})` : ""}
          </h2>
          {loading && (
            <span className="text-xs text-[var(--scanner-muted)]">Пересчёт маршрутов...</span>
          )}
        </div>

        {data && data.routes.length === 0 ? (
          <div className="rounded-xl border border-[var(--scanner-border)] bg-[var(--scanner-surface)] p-6 text-sm text-[var(--scanner-muted)]">
            С этими настройками прибыльных маршрутов не найдено.
            <div className="mt-1 text-xs">
              Капитал: {formatNumber(capital)} · до {maxSteps} шагов
              {goldBudget !== null ? ` · до ${formatNumber(goldBudget)} золота` : ""}
              {activeBlacklist.length > 0 ? ` · исключено валют: ${activeBlacklist.length}` : ""}
            </div>
          </div>
        ) : (
          data?.routes.map((route) => {
            const isExpanded = expandedIndex === route.index;
            return (
              <div
                key={`${route.index}-${route.spent}-${route.final_amount}`}
                className="rounded-xl border border-[var(--scanner-border)] bg-[var(--scanner-surface)] overflow-hidden"
              >
                <div className="p-4 flex flex-wrap items-center justify-between gap-4">
                  <div className="space-y-2 min-w-0">
                    <div className="flex flex-wrap items-center gap-2 text-sm font-medium text-[var(--scanner-ink)]">
                      <span className="text-xs text-[var(--scanner-muted)]">#{route.index + 1}</span>
                      {route.steps.map((st, idx) => (
                        <span key={`${st.give_id}-${idx}`} className="inline-flex items-center gap-1.5">
                          {idx === 0 && (
                            <>
                              {st.give_icon && (
                                <img src={st.give_icon} alt="" className="h-5 w-5 object-contain" />
                              )}
                              <span>{st.give_name}</span>
                            </>
                          )}
                          <ArrowRight className="h-3.5 w-3.5 text-[var(--scanner-muted)]" />
                          {st.get_icon && (
                            <img src={st.get_icon} alt="" className="h-5 w-5 object-contain" />
                          )}
                          <span>{st.get_name}</span>
                        </span>
                      ))}
                    </div>

                    <div className="flex flex-wrap items-center gap-3 text-xs text-[var(--scanner-muted)]">
                      <span>
                        <strong className="text-[var(--scanner-ink)]">
                          {formatNumber(route.spent)}
                        </strong>{" "}
                        →{" "}
                        <strong className="text-emerald-300">
                          {formatNumber(route.final_amount)}
                        </strong>{" "}
                        {route.base_name}
                      </span>
                      <span className="rounded bg-emerald-950/50 px-2 py-0.5 font-semibold text-emerald-300">
                        +{formatNumber(route.profit)} ({route.margin_pct.toFixed(1)}%)
                      </span>
                      <span className="inline-flex items-center gap-1">
                        <Coins className="h-3.5 w-3.5 text-[var(--scanner-accent)]" />
                        {route.total_gold !== null
                          ? `${formatNumber(route.total_gold)}${route.gold_partial ? "+" : ""}`
                          : "Нет ставок"}
                      </span>
                      <span
                        className={`rounded border px-2 py-0.5 ${riskBadgeClass(route.risk_level)}`}
                      >
                        {route.risk_label}
                      </span>
                      {route.stability_checked > 0 && (
                        <span>
                          Окупался: {route.stability_profitable}/{route.stability_checked} ч.
                        </span>
                      )}
                      {route.profit_per_10k_gold !== null && (
                        <span>
                          +{route.profit_per_10k_gold.toFixed(1)} / 10k золота
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleToggleFollow(route)}
                      className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--scanner-accent)] bg-[#2a2620] px-3 py-1.5 text-xs font-medium text-[var(--scanner-accent)] hover:bg-[#352f27] cursor-pointer"
                    >
                      <Navigation className="h-3.5 w-3.5" />
                      Следовать
                    </button>
                    <button
                      type="button"
                      onClick={() => setExpandedIndex(isExpanded ? null : route.index)}
                      className="rounded-lg border border-[var(--scanner-border)] bg-[#171920] p-1.5 text-[var(--scanner-muted)] hover:text-[var(--scanner-ink)] cursor-pointer"
                    >
                      {isExpanded ? (
                        <ChevronUp className="h-4 w-4" />
                      ) : (
                        <ChevronDown className="h-4 w-4" />
                      )}
                    </button>
                  </div>
                </div>

                {isExpanded && (
                  <div className="border-t border-[var(--scanner-border)] bg-[#171920]/60 p-4 overflow-x-auto">
                    <table className="w-full text-left text-xs">
                      <thead className="text-[var(--scanner-muted)] border-b border-[var(--scanner-border)]">
                        <tr>
                          <th className="pb-2 pr-4">Шаг</th>
                          <th className="pb-2 pr-4">Отдать</th>
                          <th className="pb-2 pr-4">Получить</th>
                          <th className="pb-2 pr-4">Безопасный курс</th>
                          <th className="pb-2 pr-4">Объём/ч</th>
                          <th className="pb-2 pr-4">Изм. цены</th>
                          <th className="pb-2">Золото</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-[var(--scanner-border)]/50">
                        {route.steps.map((st, idx) => (
                          <tr key={idx}>
                            <td className="py-2 pr-4 text-[var(--scanner-muted)]">
                              {idx + 1}
                              {st.is_break_even && (
                                <span
                                  title="Узкое место по безубыточности"
                                  className="ml-1.5 rounded bg-amber-950/60 px-1.5 py-0.5 text-[10px] text-amber-300"
                                >
                                  BE
                                </span>
                              )}
                            </td>
                            <td className="py-2 pr-4 font-medium text-[var(--scanner-ink)]">
                              {formatNumber(st.paid)} × {st.give_name}
                            </td>
                            <td className="py-2 pr-4 font-medium text-emerald-300">
                              {formatNumber(st.received)} × {st.get_name}
                            </td>
                            <td className="py-2 pr-4 text-[var(--scanner-muted)]">
                              1 : {st.rate.toFixed(4)}
                            </td>
                            <td className="py-2 pr-4 text-[var(--scanner-muted)]">
                              {st.hourly_volume !== null ? formatNumber(st.hourly_volume) : "—"}
                            </td>
                            <td className="py-2 pr-4">
                              {st.price_change_pct !== null ? (
                                <span
                                  className={
                                    st.price_change_pct >= 0 ? "text-emerald-300" : "text-rose-300"
                                  }
                                >
                                  {st.price_change_pct >= 0 ? "+" : ""}
                                  {st.price_change_pct.toFixed(1)}%
                                </span>
                              ) : (
                                <span className="text-[var(--scanner-muted)]">—</span>
                              )}
                            </td>
                            <td className="py-2 text-[var(--scanner-muted)]">
                              {st.gold_cost !== null ? formatNumber(st.gold_cost) : "—"}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            );
          })
        )}
      </section>
    </div>
  );
}
