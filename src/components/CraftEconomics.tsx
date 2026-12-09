import { useState } from "react";
import type { NinjaBuild } from "../lib/ninja";

export function CraftEconomics({ reference, probability, estimatedCost }: {
  reference?: NinjaBuild; probability: number | null; estimatedCost?: number;
}) {
  const [values, setValues] = useState<Record<string, string>>({});
  const fields = [
    ["current", "Цена предмета сейчас"], ["cost", "Стоимость шага с оменом, если нужен"],
    ["hit", "Цена после успеха"], ["miss", "Цена после промаха"],
  ];
  const cost = values.cost ?? estimatedCost?.toFixed(2) ?? "";
  const gain = probability !== null && [values.current, cost, values.hit, values.miss].every(value => value)
    ? probability * Number(values.hit) + (1 - probability) * Number(values.miss) - Number(values.current) - Number(cost)
    : null;
  if (!reference || probability === null || probability === 0) return null;
  return <>
    <small>Укажи цены сопоставимых лотов в Сферах возвышения.</small>
    <div className="craft-economics">
      {fields.map(([id, label]) => <label key={id}>{label}
        <input type="number" min="0" step="any" value={id === "cost" ? cost : values[id] ?? ""}
          onChange={event => {
            const value = event.target.value;
            setValues(current => ({ ...current, [id]: value }));
          }} />
        {id === "cost" && estimatedCost !== undefined && <small>Цена GGG: {estimatedCost.toFixed(2)} Возв.</small>}
      </label>)}
    </div>
    {gain !== null ? <p className="ported-info">{gain > 0.000001 ? "Докрафчивать" : "Остановиться"} · {gain.toFixed(2)} Сферы возвышения.</p>
      : <a href="https://ru.pathofexile.com/trade2" target="_blank" rel="noreferrer">Посмотреть цены на PoE 2 Trade</a>}
  </>;
}
