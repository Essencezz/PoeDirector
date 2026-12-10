import { TradeView } from "./TradeView";
import { ChevronDown, Star } from "lucide-react";
import { MarketChart } from "./MarketChart";
import { useEffect, useMemo, useRef, useState } from "react";
import { ninjaEconomyUrl } from "../lib/leagues";
import { getMarketHistory, saveMarketFavorites, type MarketCurrency, type MarketHistory } from "../lib/tauri";

const periods = [["7д", 168], ["3д", 72], ["1д", 24], ["6ч", 6], ["1ч", 1]] as const;
const sorts = ["По объёму", "Рост %", "Падение %", "Избранные сверху"];
const divine = "Metadata/Items/Currency/CurrencyModValues";
const quotePrice = (price: number) => Number(price.toPrecision(4)).toLocaleString("ru-RU", {maximumSignificantDigits: 4});

const percent = new Intl.NumberFormat("ru-RU", {
  style: "percent", minimumFractionDigits: 2, maximumFractionDigits: 2, signDisplay: "exceptZero",
});

function change(row: MarketCurrency) {
  const first = row.points[0]?.[1];
  const last = row.points.at(-1)?.[1];
  return row.points.length > 1 && first > 0 && last !== undefined ? last / first - 1 : null;
}

export function MarketView({ league, archived, refreshNonce, utc, period, setPeriod, active }: {
  league: string; archived: boolean; refreshNonce: number; utc: boolean;
  period: number; setPeriod: (hours: number) => void; active: boolean;
}) {
  const [tab, setTab] = useState("history");
  const [data, setData] = useState<MarketHistory | null>(null);
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState(sorts[0]);
  const [onlyFavorites, setOnlyFavorites] = useState(false);
  const [limit, setLimit] = useState(50);
  const [saving, setSaving] = useState(false);
  const [openCharts, setOpenCharts] = useState<Record<string, boolean>>({});
  const loaded = useRef<{ league: string; archived: boolean; period: number; refreshNonce: number } | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!active) return;
    const previous = loaded.current;
    if (previous?.league === league && previous.archived === archived &&
        previous.period === period && previous.refreshNonce === refreshNonce) return;
    let current = true;
    if (previous?.league !== league || previous.archived !== archived || previous.period !== period) {
      setData(null);
      setLimit(50);
    }
    setError("");
    getMarketHistory(league, period, archived).then(result => {
      if (current) {
        loaded.current = { league, archived, period, refreshNonce };
        setData(result);
      }
    }).catch(reason => {
      if (current) setError(String(reason));
    });
    return () => { current = false; };
  }, [active, league, archived, period, refreshNonce]);

  const favorites = useMemo(() => new Set(data?.favorites), [data?.favorites]);
  const rows = useMemo(() => {
    const search = query.trim().toLowerCase();
    const filtered = (data?.currencies ?? []).filter(row =>
      (!onlyFavorites || favorites.size === 0 || favorites.has(row.id)) &&
      row.name.toLowerCase().includes(search));
    if (sort === sorts[1]) filtered.sort((a, b) => (change(b) ?? -Infinity) - (change(a) ?? -Infinity));
    if (sort === sorts[2]) filtered.sort((a, b) => (change(a) ?? Infinity) - (change(b) ?? Infinity));
    if (sort === sorts[3]) filtered.sort((a, b) => Number(favorites.has(b.id)) - Number(favorites.has(a.id)));
    return filtered;
  }, [data?.currencies, favorites, onlyFavorites, query, sort]);
  const ranked = useMemo(() => (data?.currencies ?? []).filter(row => change(row) !== null)
    .sort((a, b) => change(b)! - change(a)!), [data?.currencies]);
  const leader = (row: MarketCurrency | undefined) =>
    row ? `${row.name} (${percent.format(change(row)!)})` : "Нет данных";

  async function toggleFavorite(id: string) {
    const next = favorites.has(id) ? [...favorites].filter(item => item !== id) : [...favorites, id];
    setSaving(true);
    try {
      await saveMarketFavorites(next);
      setData(current => current && { ...current, favorites: next });
    } catch (reason) {
      setError(String(reason));
    } finally {
      setSaving(false);
    }
  }

  return <div className="ported-screen">
    <div role="tablist" aria-label="Обзор рынка" className="ported-tabs">
      <button role="tab" aria-selected={archived || tab === "history"} onClick={() => setTab("history")}>История валют</button>
      {!archived && <button role="tab" aria-selected={tab === "trade"} onClick={() => setTab("trade")}>Поиск на Trade</button>}
    </div>
    {archived && <a className="ported-primary" href={ninjaEconomyUrl(league)} target="_blank" rel="noreferrer">
      Открыть экономику лиги на poe.ninja
    </a>}
    {!archived && tab === "trade" ? <TradeView key={league} league={league} /> : <>
      <div>
        <p>Период изменения цены</p>
        <div className="ported-period">
          {periods.map(([label, hours]) => <button key={hours} aria-pressed={period === hours}
            onClick={() => setPeriod(hours)}>{label}</button>)}
        </div>
      </div>
      <small>{archived ? "Период отсчитывается от последнего сохранённого часа GGG."
        : "Показываем, как изменилась цена за выбранный период по данным GGG."}</small>
      {error && <p role="alert">{error}</p>}
      {!data && !error && <p role="status">Загрузка истории…</p>}
      {data && data.currencies.length === 0 && <p className="ported-info">Пока нет сохранённых данных для этой лиги за выбранный период.</p>}
      {data && data.currencies.length > 0 && <>
        <div className="market-kpi-bar">
          <div className="market-kpi-card"><small>Валют с ценами</small><strong>{data.currencies.length}</strong></div>
          <div className="market-kpi-card"><small>Избранных</small><strong>{favorites.size}</strong></div>
          <div className="market-kpi-card"><small>Лидер роста</small><strong className="market-change-up">{leader(ranked[0])}</strong></div>
          <div className="market-kpi-card"><small>Лидер падения</small><strong className="market-change-down">{leader(ranked.at(-1))}</strong></div>
        </div>
        <div className="ported-market-filters">
          <label>Поиск валюты<input placeholder="Название валюты…" value={query} onChange={event => setQuery(event.target.value)} /></label>
          <label>Сортировка<select value={sort} onChange={event => setSort(event.target.value)}>
            {sorts.map(value => <option key={value}>{value}</option>)}
          </select></label>
          {favorites.size > 0 && <label className="ported-check"><input type="checkbox" checked={onlyFavorites}
            onChange={event => setOnlyFavorites(event.target.checked)} />Только избранные</label>}
        </div>
        {rows.length === 0 && <div className="ported-info">Ничего не найдено. <button
          onClick={() => { setQuery(""); setOnlyFavorites(false); setSort(sorts[0]); }}>Сбросить фильтры</button></div>}
        {rows.slice(0, limit).map(row => {
          const delta = change(row);
          const price = row.points.at(-1)?.[1];
          const direction = delta === null || delta === 0 ? "flat" : delta > 0 ? "up" : "down";
          const chartKey = `${league}:${row.id}`;
          const opened = !!openCharts[chartKey];
          return <div key={row.id} className="ported-market-row">
            <div className="market-currency-row">
            <button disabled={saving} aria-pressed={favorites.has(row.id)} aria-label={`${favorites.has(row.id) ? "Убрать из избранного" : "В избранное"}: ${row.name}`}
              onClick={() => void toggleFavorite(row.id)}><Star size={16} fill={favorites.has(row.id) ? "currentColor" : "none"}/></button>
            <span className="scanner-currency">{row.icon && <img src={row.icon} alt="" />}{row.name}</span>
            <span className="market-currency-price">{price === undefined ? "Нет данных" : `${quotePrice(price)} ${row.id === divine ? "Возв." : "Бож."}`}</span>
            <span className={`market-change-${direction}`}>{delta === null ? "Мало данных" : percent.format(delta)}</span>
            <button aria-expanded={opened} aria-label={`${opened ? "Свернуть" : "Раскрыть"} график: ${row.name}`}
              onClick={() => setOpenCharts(current => ({ ...current, [chartKey]: !opened }))}>
              <ChevronDown size={16} style={{ rotate: opened ? "180deg" : undefined }} />
            </button>
            </div>
            {opened && <MarketChart row={row} hours={period} utc={utc} archiveEnd={data.archive_end} />}
          </div>;
        })}
        {limit < rows.length && <button onClick={() => setLimit(limit + 50)}>Показать ещё {Math.min(50, rows.length - limit)} · {limit} из {rows.length}</button>}
      </>}
    </>}
  </div>;
}
