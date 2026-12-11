import { CurrencyPicker } from "./CurrencyPicker";
import { useEffect, useMemo, useRef, useState } from "react";
import { Info, Minus, Plus, X } from "lucide-react";
import { FollowStep, RouteDetails, RouteSummary } from "./FlipRoute";
import { RecipeList } from "./RecipeList";
import {
  getFlipRoutes,
  replayFlipRoute,
  type RouteReplay,
  saveFlipBlacklist,
  type CurrencyOption,
  type FlipResponse,
  type FlipRouteDto,
  type FlipSortMode,
} from "../lib/tauri";

interface FlipViewProps {
  league: string;
  refreshNonce: number;
  utc: boolean;
  active: boolean;
}

const goldCoin = new URL("../../gold-coin.webp", import.meta.url).href;

const STEP_OPTIONS = [2, 3, 4, 5] as const;

const SORT_OPTIONS: { value: FlipSortMode; label: string }[] = [
  { value: "optimal", label: "Оптимальный" },
  { value: "profit", label: "По прибыли" },
  { value: "margin", label: "По марже %" },
  { value: "gold", label: "На 10 000 золота" },
];

function formatNumber(n: number): string {
  return n.toLocaleString("ru-RU");
}

function formatPriceHour(hour: number, utc: boolean): string {
  const format = new Intl.DateTimeFormat("ru-RU", {
    day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
    timeZone: utc ? "UTC" : undefined,
  });
  return `${format.formatRange(hour * 1000, (hour + 3600) * 1000)}${utc ? " UTC" : ""}`;
}

function NumberControl({ label, value, min, placeholder, help, gold, onChange }: {
  label: string; value: string; min: number; placeholder?: string; help: string; gold?: boolean;
  onChange: (value: string) => void;
}) {
  const numeric = value === "" ? min : Number(value);
  const step = (offset: number) => onChange(String(Math.max(min, numeric + offset)));
  return <div className="flip-number">
    <label>
      <span className="flip-number-label">
        {gold && <img src={goldCoin} alt="" />}{label}<span title={help} aria-label={help}><Info size={16} aria-hidden="true" /></span>
      </span>
      <span className="flip-number-field">
        <input type="number" min={min} step="1" placeholder={placeholder} value={value}
          onChange={event => onChange(event.target.value)} />
        <button type="button" aria-label={`Уменьшить: ${label}`} disabled={numeric <= min} onClick={() => step(-1)}><Minus size={16} /></button>
        <button type="button" aria-label={`Увеличить: ${label}`} onClick={() => step(1)}><Plus size={16} /></button>
      </span>
    </label>
  </div>;
}

export function FlipView({ league, refreshNonce, utc, active }: FlipViewProps) {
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
  const [openAlternative, setOpenAlternative] = useState<number | null>(null);
  const [expandedIndex, setExpandedIndex] = useState<number | null>(null);
  const [followRoute, setFollowRoute] = useState<FlipRouteDto | null>(null);
  const [replay, setReplay] = useState<RouteReplay | null>(null);
  const [followStep, setFollowStep] = useState<number>(0);

  const requestRef = useRef<{ key: string; promise: Promise<FlipResponse> } | null>(null);

  const capital = Math.max(1, parseInt(capitalInput, 10) || 100);
  const goldBudget = goldInput.trim() === "" ? null : Math.max(0, parseInt(goldInput, 10) || 0);

  useEffect(() => {
    if (!active || followRoute) return;
    let cancelled = false;
    const request = {
      league,
      capital,
      base: selectedBase,
      max_steps: maxSteps,
      sort_mode: sortMode,
      gold_budget: goldBudget,
      blacklist,
    };
    const key = JSON.stringify([refreshNonce, request]);
    async function load() {
      const previous = requestRef.current;
      // Keep at most one calculation running, even during rapid changes.
      if (previous && previous.key !== key) await previous.promise.catch(() => {});
      if (cancelled) return;
      setLoading(true);
      setErrorText(null);
      const current = requestRef.current?.key === key ? requestRef.current : {
        key, promise: getFlipRoutes(request),
      };
      requestRef.current = current;
      try {
        const result = await current.promise;
        if (!cancelled) setData(result);
      } catch (error) {
        if (requestRef.current === current) requestRef.current = null;
        if (!cancelled) setErrorText(String(error));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    const timer = window.setTimeout(() => void load(), requestRef.current ? 160 : 0);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [active, followRoute, league, capital, selectedBase, maxSteps, sortMode, goldBudget, blacklist, refreshNonce]);

  useEffect(() => {
    if (!active) return;
    setReplay(null);
    const remaining = followRoute?.steps.slice(followStep);
    if (!remaining?.length) return;
    let current = true;
    replayFlipRoute(league, remaining.map(step => [step.give_id, step.get_id]), remaining[0].paid)
      .then(value => { if (current) setReplay(value); }).catch(() => {});
    return () => { current = false; };
  }, [active, followRoute, followStep, league, refreshNonce]);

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
    setExpandedIndex(route.index);
    setOpenAlternative(null);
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
        Для этой лиги пока нет сохранённых данных об обменах.
        Нажмите «Обновить» или дождитесь автоматической загрузки.
      </div>
    );
  }

  const remainingFees = followRoute?.steps.slice(followStep).map(step => step.gold_cost) ?? [];
  const knownFees = remainingFees.filter((fee): fee is number => fee !== null);
  const priceHour = replay?.price_hour ?? data?.price_hour;

  function routeCard(route: FlipRouteDto, following = false) {
    const opened = (following ? openAlternative : expandedIndex) === route.index;
    const setOpen = following ? setOpenAlternative : setExpandedIndex;
    return <div className="route-item" key={route.index}>
      <RouteSummary route={route} opened={opened} toggle={() => setOpen(opened ? null : route.index)} />
      {opened && <RouteDetails route={route} start={following ? undefined : () => handleToggleFollow(route)} />}
    </div>;
  }

  return (
    <div className="space-y-6">
      {/* Filters Panel */}
      {!followRoute && <section className="flip-filters">
        <div className="flip-filter-amounts">
          <NumberControl label="Стартовый капитал в валюте" value={capitalInput} min={1} onChange={setCapitalInput}
            help="Подбор проверяет целые суммы в пределах ±15% от указанного капитала." />
          <CurrencyPicker options={currencies} value={activeBase} onChange={setSelectedBase} />
          <NumberControl label="Максимальное количество золота" value={goldInput} min={0} onChange={setGoldInput}
            help="Учитываются только обмены, для которых известна комиссия." placeholder="Без лимита" gold />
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
                    className="inline-flex items-center gap-1.5 rounded-full border border-[var(--scanner-border)] bg-[var(--theme-control,#171920)] px-2.5 py-1 text-xs text-[var(--scanner-ink)]"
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
          <div className="relative" onBlur={event => {
            if (!event.currentTarget.contains(event.relatedTarget)) setBlacklistQuery("");
          }} onKeyDown={event => {
            if (event.key === "Escape") setBlacklistQuery("");
          }}>
            <input
              type="text"
              value={blacklistQuery}
              onChange={(e) => setBlacklistQuery(e.target.value)}
              placeholder="Выберите валюты"
              className="w-full rounded-lg border border-[var(--scanner-border)] bg-[var(--theme-control,#171920)] px-3 py-1.5 text-sm text-[var(--scanner-ink)] placeholder:text-[var(--scanner-muted)]/60 outline-none focus:border-[var(--scanner-accent)]"
            />
            {blacklistQuery.trim() !== "" && availableToExclude.length > 0 && (
              <div className="dropdown-panel flex flex-wrap gap-1.5">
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
        <div className="flip-filter-options">
          <div className="space-y-1.5">
            <div className="text-sm text-[var(--scanner-muted)]">Максимальное количество шагов</div>
            <div className="flip-segments">
              {STEP_OPTIONS.map((step) => (
                <button
                  key={step}
                  type="button"
                  onClick={() => setMaxSteps(step)}
                  aria-pressed={maxSteps === step}
                >
                  {step}
                </button>
              ))}
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="text-sm text-[var(--scanner-muted)]">Сортировка</div>
            <div className="flip-segments">
              {SORT_OPTIONS.map((opt) => (
                <button
                  key={opt.value}
                  type="button"
                  onClick={() => setSortMode(opt.value)}
                  aria-pressed={sortMode === opt.value}
                >
                  {opt.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      </section>}

      {!followRoute && <small title="Начальная сумма может отличаться от указанной на 15% в обе стороны. Прибыль считается с запасом на случай изменения курса.">Как рассчитан маршрут</small>}
      <section className="route-picker">
        <div className="route-picker-title">Варианты маршрутов</div>
        {priceHour != null && <small className="follow-note">
          Расчёт по обменам за {formatPriceHour(priceHour, utc)}.
          {!followRoute && data && priceHour < data.boundary - 3600 && " За более поздние часы данных пока нет."}
        </small>}
        {loading && <small role="status">Пересчёт маршрутов…</small>}
        {data?.routes.length === 0 && !followRoute && <div className="ported-info">
          С этими настройками прибыльных маршрутов не найдено.
          <div>Капитал: {formatNumber(capital)} · до {maxSteps} шагов
            {goldBudget !== null && ` · до ${formatNumber(goldBudget)} золота`}
            {activeBlacklist.length > 0 && ` · исключено валют: ${activeBlacklist.length}`}
          </div>
        </div>}
        <div className="route-picker-list">
          {followRoute ? <>
            {data?.routes.filter(route => route.index < followRoute.index).map(route => routeCard(route, true))}
            <div className="flip-follow-card">
              <div className="flip-follow-tab">Следование</div>
              <div className="flip-follow-panel">
                <RouteSummary route={followRoute} opened={expandedIndex === followRoute.index}
                  toggle={() => setExpandedIndex(expandedIndex === followRoute.index ? null : followRoute.index)} />
                {expandedIndex === followRoute.index && <div className="flip-follow-steps">
                  <RouteDetails route={followRoute} />
                  <div className="flip-follow-toolbar flip-follow-controls">
                    <strong>{followStep < followRoute.steps.length
                      ? `Текущий шаг ${followStep + 1} из ${followRoute.steps.length}` : "Маршрут завершён"}</strong>
                    <button type="button" onClick={() => setFollowRoute(null)}>Завершить следование</button>
                  </div>
                  {remainingFees.length > 0 && <small className="follow-note">
                    {knownFees.length ? `Осталось по плану ${formatNumber(knownFees.reduce((sum, fee) => sum + fee, 0))} золота${knownFees.length < remainingFees.length ? " плюс неизвестные комиссии" : ""}`
                      : "Комиссия оставшихся обменов неизвестна"}
                  </small>}
                  <small className="follow-note">{followRoute.stability_checked
                    ? `Маршрут был бы прибыльным в ${followRoute.stability_profitable} из ${followRoute.stability_checked} часов, для которых есть цены.`
                    : "Пока мало данных, чтобы проверить, был ли маршрут прибыльным в прошлые часы."}</small>
                  {replay && !replay.failure && replay.quotes.length > 0 && <p className="ported-info">
                    По этим ценам в конце маршрута получится примерно {formatNumber(replay.quotes.at(-1)![1])} × {followRoute.base_name}.
                  </p>}
                  {replay?.failure && <p role="status">
                    По этим данным шаг {followStep + replay.quotes.length + 1} рассчитать не получится.
                    {replay.failure === "missing" && " В сводке нет обменов для этой пары валют."}
                    {replay.failure === "volume" && " За этот час обменяли слишком мало валюты для такой заявки."}
                    {replay.failure === "zero" && " За эту сумму не получается купить даже одну единицу."}
                  </p>}
                  {followStep > 0 && <details className="flip-exchange"><summary>Выполненные обмены · {followStep}</summary>
                    {followRoute.steps.slice(0, followStep).map((step, index) =>
                      <FollowStep key={index} step={step} index={index} league={league} utc={utc} />)}
                  </details>}
                  {followRoute.steps.slice(followStep).map((step, offset) =>
                    <FollowStep key={followStep + offset} step={step} quote={replay?.quotes[offset]}
                      index={followStep + offset} league={league} utc={utc}
                      complete={offset === 0 ? () => setFollowStep(current => current + 1) : undefined} />)}
                </div>}
              </div>
            </div>
            {data?.routes.filter(route => route.index > followRoute.index).map(route => routeCard(route, true))}
          </> : data?.routes.map(route => routeCard(route))}
        </div>
      </section>
      {data && !followRoute && <RecipeList recipes={data.recipes ?? []} />}
    </div>
  );
}
