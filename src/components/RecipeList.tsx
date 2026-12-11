import { useState } from "react";
import { ArrowRight, ChevronDown, Plus } from "lucide-react";
import type { RecipeDto, RecipeItemDto } from "../lib/tauri";

const goldCoin = new URL("../../gold-coin.webp", import.meta.url).href;
const num = (value: number, digits = 1) => value.toLocaleString("ru-RU", { maximumFractionDigits: digits });
const duration = (minutes: number) => minutes < 60
  ? `~${Math.max(1, Math.round(minutes))} мин`
  : `~${(minutes / 60).toLocaleString("ru-RU", { maximumFractionDigits: 1 })} ч`;

function Icon({ name, icon }: { name: string; icon: string | null }) {
  return icon ? <img src={icon} alt={name} title={name} /> : <span>{name}</span>;
}

function ItemDetail({ item, cur }: { item: RecipeItemDto; cur: string }) {
  return <span className="recipe-item">
    <Icon name={item.name} icon={item.icon} />
    <span>{item.qty} × {item.name}</span>
    {item.value !== null && <small>≈ {num(item.value)} {cur}{item.via ? ` (через ${item.via})` : ""}</small>}
  </span>;
}

export function RecipeList({ recipes }: { recipes: RecipeDto[] }) {
  const [expanded, setExpanded] = useState<string | null>(null);
  if (!recipes.length) return null;
  return <section className="route-picker recipe-picker">
    <div className="route-picker-title">Крафт-флипы</div>
    <div className="route-picker-list">
      {recipes.map(r => {
        const opened = expanded === r.id;
        const profitable = (r.profit ?? 0) > 0;
        const curIcon = <Icon name={r.currency_name} icon={r.currency_icon} />;
        return <div key={r.id} className={`route-item${!r.available || !profitable ? " recipe-dim" : ""}`}>
          <button type="button" className="route-option" aria-expanded={opened}
            onClick={() => setExpanded(opened ? null : r.id)}>
            <span className="route-chain">
              {r.inputs.map((inp, idx) => <span key={inp.id} className="route-chain">
                {idx > 0 && <Plus className="route-arrow" size={16} aria-hidden="true" />}
                <Icon name={`${inp.qty} × ${inp.name}`} icon={inp.icon} />
              </span>)}
              <ArrowRight className="route-arrow" size={16} aria-hidden="true" />
              <Icon name={r.name} icon={r.icon} />
              <span className="recipe-title">{r.name}</span>
            </span>
            {r.available && r.cost !== null && r.revenue !== null ? <span className="route-metrics">
              <span className="route-amount" title="Затраты за крафт">{num(r.cost)} {curIcon}</span>
              <ArrowRight className="route-arrow" size={16} aria-hidden="true" />
              <span className={`route-amount${profitable ? " route-profit" : ""}`} title="Выручка за крафт">
                {num(r.revenue)} {curIcon}
              </span>
              {r.margin_pct !== null && <span className="route-margin">
                {r.margin_pct >= 0 ? "+" : ""}{num(r.margin_pct)}%
              </span>}
              {r.minutes_per_craft !== null && <span className="route-time">{duration(r.minutes_per_craft)}</span>}
              {r.gold_per_craft !== null && <span className="route-gold">
                <img src={goldCoin} alt="Золото" />{num(r.gold_per_craft, 0)}
              </span>}
            </span> : <span className="route-margin">Нет сделок за час</span>}
            <span className="route-chevron"><ChevronDown size={18} /></span>
          </button>
          {opened && <div className="route-details">
            <div className="recipe-body">
              {r.inputs.map(i => <ItemDetail key={i.id} item={i} cur={r.currency_name} />)}
              <ArrowRight className="route-arrow" size={16} aria-hidden="true" />
              <ItemDetail item={r.output} cur={r.currency_name} />
            </div>
            <div className="route-details-note">
              {r.note && <span>{r.note}</span>}
              {r.available && r.profit !== null && <span>
                Прибыль · {r.profit >= 0 ? "+" : ""}{num(r.profit)} {r.currency_name} за крафт
                {r.profit_per_hour !== null && profitable && ` · ${num(r.profit_per_hour)} ${r.currency_name}/ч`}
              </span>}
              {r.max_crafts_per_hour !== null && <span>Рынок · ~{num(r.max_crafts_per_hour)} крафтов/ч</span>}
              {r.stability_checked > 0 && <span>В плюсе в {r.stability_profitable} из {r.stability_checked} прошлых часов</span>}
            </div>
          </div>}
        </div>;
      })}
    </div>
  </section>;
}
