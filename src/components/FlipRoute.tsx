import { useEffect, useState } from "react";
import { ArrowRight, ChevronDown } from "lucide-react";
import { MarketChart } from "./MarketChart";
import { getMarketHistory, type FlipRouteDto, type FlipStepDto, type MarketCurrency } from "../lib/tauri";
const goldCoin = new URL("../../gold-coin.webp", import.meta.url).href;

const count = (value: number) => value.toLocaleString("ru-RU");
const duration = (minutes: number) => minutes < 60
  ? `~${Math.max(1, Math.round(minutes))} мин`
  : `~${(minutes / 60).toLocaleString("ru-RU", { maximumFractionDigits: 1 })} ч`;

export function RouteSummary({ route, opened, toggle }: { route: FlipRouteDto; opened: boolean; toggle: () => void }) {
  const steps = route.steps;
  const first = steps[0];
  return <button type="button" className="route-option" aria-expanded={opened} onClick={toggle}>
    <span className="route-chain">
      <span className="route-rank">#{route.index + 1}</span>
      {first && <CurrencyIcon name={first.give_name} icon={first.give_icon} />}
      {steps.map((step, index) => <span key={index} className="route-chain">
        <ArrowRight className="route-arrow" size={16} aria-hidden="true" /><CurrencyIcon name={step.get_name} icon={step.get_icon} />
      </span>)}
    </span>
    <span className="route-metrics">
      <span className="route-amount" title="Начальная сумма">{count(route.spent)} <CurrencyIcon name={route.base_name} icon={first?.give_icon ?? null} /></span>
      <ArrowRight className="route-arrow" size={16} aria-hidden="true" />
      <span className="route-amount route-profit" title="Итоговая сумма">{count(route.final_amount)} <CurrencyIcon name={route.base_name} icon={first?.give_icon ?? null} /></span>
      <span className="route-margin">{route.margin_pct >= 0 ? "+" : ""}{route.margin_pct.toFixed(1)}%</span>
      {route.est_minutes !== null && <span className="route-time" title="Ожидаемое время исполнения заявок по рыночному курсу">{duration(route.est_minutes)}</span>}
      <span className="route-gold"><img src={goldCoin} alt="Золото" />{route.total_gold === null
        ? "Нет ставок" : `${count(route.total_gold)}${route.gold_partial ? "+" : ""}`}</span>
    </span>
    <span className="route-risk">{route.risk_label}</span>
    <span className="route-chevron"><ChevronDown size={18} /></span>
  </button>;
}

function CurrencyIcon({ name, icon }: { name: string; icon: string | null }) {
  const [failed, setFailed] = useState<string | null>(null);
  return icon && icon !== failed
    ? <img src={icon} alt={name} title={name} onError={() => setFailed(icon)} />
    : <span>{name}</span>;
}

export function RouteDetails({ route, start }: { route: FlipRouteDto; start?: () => void }) {
  return <div className="route-details">
    <dl className="route-detail-grid">
      <div><dt>Старт</dt><dd>{count(route.spent)} · {route.base_name}</dd></div>
      <div><dt>Финиш</dt><dd>{count(route.final_amount)} · {route.base_name}</dd></div>
      <div><dt>Прибыль</dt><dd>+{count(route.profit)} · {route.base_name}</dd></div>
    </dl>
    <div className="route-details-note">
      <span>{route.risk_label}{route.stability_checked > 0 &&
        ` · Прибыль в ${route.stability_profitable} из ${route.stability_checked} прошлых часов`}</span>
      {route.profit_per_10k_gold !== null && <span>Прибыль на 10 000 золота · {route.profit_per_10k_gold.toLocaleString("ru-RU", { maximumFractionDigits: 2 })} {route.base_name}</span>}
      {route.est_minutes !== null && <span>Время · {duration(route.est_minutes)}{route.profit_per_hour !== null &&
        ` · ${route.profit_per_hour.toLocaleString("ru-RU", { maximumFractionDigits: 1 })} ${route.base_name}/ч`}</span>}
    </div>
    {start && <button type="button" className="route-follow" onClick={start}>Следовать маршруту</button>}
  </div>;
}

export function FollowStep({ step, index, league, utc, complete, quote }: {
  step: FlipStepDto; index: number; league: string; utc: boolean; complete?: () => void; quote?: [number, number];
}) {
  const [opened, setOpened] = useState(false);
  const [rows, setRows] = useState<MarketCurrency[] | null>(null);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState("");
  useEffect(() => {
    if (!opened) return;
    let active = true;
    getMarketHistory(league, 24).then(data => {
      if (active) setRows(data.currencies.filter(row => row.id === step.give_id || row.id === step.get_id));
    }).catch(reason => { if (active) setError(String(reason)); });
    return () => { active = false; };
  }, [opened, league, step.give_id, step.get_id]);

  async function copy(label: string, amount: number) {
    try {
      await navigator.clipboard.writeText(String(amount));
      setCopied(label);
    } catch {
      setError("Не удалось скопировать количество.");
    }
  }

  return <div className="flip-exchange">
    <div className="scanner-step">
      <span className="scanner-step-number">{index + 1}.</span>
      <div className="scanner-step-body">
        <div className="scanner-step-exchange">
          <button className="copy-currency" title="Скопировать количество" onClick={() => void copy("Отдать", step.paid)}>
            <small>Отдать</small><span className="scanner-currency"><CurrencyIcon name={step.give_name} icon={step.give_icon} />
              <span>{count(step.paid)} × {step.give_name}</span></span>
          </button>
          <ArrowRight className="scanner-step-arrow" size={16} aria-hidden="true" />
          <button className="copy-currency" title="Скопировать количество" onClick={() => void copy("Получить", step.received)}>
            <small>Получить</small><span className="scanner-currency"><CurrencyIcon name={step.get_name} icon={step.get_icon} />
              <span>{count(step.received)} × {step.get_name}</span></span>
          </button>
        </div>
        <div className="scanner-step-gold">Золото · {step.gold_cost === null ? "Нет ставки" : <strong>{count(step.gold_cost)}</strong>}{step.est_minutes !== null && ` · исполнение ${duration(step.est_minutes)}`}</div>
      </div>
    </div>
    {step.break_even_received !== null && <small>Чтобы не уйти в минус, за {count(step.paid)} × {step.give_name} нужно получить хотя бы {count(step.break_even_received)} × {step.get_name}.</small>}
    {quote && (quote[0] !== step.paid || quote[1] !== step.received) && <small>По новым ценам · {count(quote[0])} × {step.give_name} → {count(quote[1])} × {step.get_name}</small>}
    {copied && <small role="status">{copied} · количество скопировано</small>}
    {error && <small role="alert">{error}</small>}
    <div className="flip-follow-controls">
      {complete && <button type="button" className="route-follow" onClick={complete}>Обмен выполнен</button>}
      <button type="button" aria-expanded={opened} onClick={() => setOpened(!opened)}>
        {opened ? "Скрыть графики" : "Графики"}
      </button>
    </div>
    {opened && (rows?.length ? <div className="flip-chart-grid">
      {rows.map(row => <MarketChart key={row.id} row={row} hours={24} utc={utc} />)}
    </div> : <small>{rows ? "Пока нет почасовых данных GGG" : "Загрузка истории…"}</small>)}
  </div>;
}
