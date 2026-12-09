import { CraftEconomics } from "./CraftEconomics";
import { actionCost, buildTargets, chance } from "../lib/craftValue";
import type { NinjaBuild } from "../lib/ninja";
import { useEffect, useMemo, useState } from "react";
import { getCraftActions, type CraftAction, type CraftItem, type CraftPool } from "../lib/tauri";

const sideName = (side: string) => side === "PREFIX" ? "Префикс" : "Суффикс";
const percent = new Intl.NumberFormat("ru-RU", { style: "percent", maximumFractionDigits: 2 });

export function CraftSimulator({ item, pools, original, builds, prices }: { item: CraftItem; pools: CraftPool[]; original: string; builds: NinjaBuild[]; prices: Record<string, number> }) {
  const [poolName, setPoolName] = useState(pools.length === 1 ? pools[0].name : "");
  const pool = pools.find(candidate => candidate.name === poolName);
  if (!pools.length) return <div className="ported-info">
    <p>Для этой базы пока нет проверенного каталога исходов.</p>
    <a href="https://beta.craftofexile.com/?game=poe2" target="_blank" rel="noreferrer">Открыть Craft of Exile</a>
  </div>;
  return <>
    {pools.length > 1 && <label>Пул модификаторов базы<select value={poolName} onChange={event => setPoolName(event.target.value)}>
      <option value="">Выберите вариант</option>
      {pools.map(candidate => <option key={candidate.name}>{candidate.name}</option>)}
    </select></label>}
    {pool && <CraftPoolView key={pool.name} pool={pool} item={item} original={original} builds={builds} prices={prices} />}
  </>;
}

function CraftPoolView({ pool, item, original, builds, prices }: { pool: CraftPool; item: CraftItem; original: string; builds: NinjaBuild[]; prices: Record<string, number> }) {
  const [referenceId, setReferenceId] = useState("");
  const [tierOnly, setTierOnly] = useState(true);
  const [choices, setChoices] = useState<Record<number, string>>({});
  const [tabletLimit, setTabletLimit] = useState(item.rarity === "Редкий" ? 3 : 2);
  const [history, setHistory] = useState<{ rarity: string; id: string; description: string }[]>([]);
  const [actions, setActions] = useState<CraftAction[] | null>(null);
  const [tool, setTool] = useState("");
  const [result, setResult] = useState("");
  const [error, setError] = useState("");

  const ids = useMemo(() => pool.matches.map((matches, index) =>
    matches.length === 1 ? matches[0] : choices[index] ?? "").concat(history.map(step => step.id)),
  [pool, choices, history]);
  const unresolved = ids.includes("");
  const rarity = history.at(-1)?.rarity ?? item.rarity;

  useEffect(() => {
    setActions(null);
    setTool("");
    setResult("");
    setError("");
    if (unresolved) return;
    let active = true;
    getCraftActions({
      pool: pool.name, rarity, level: item.level ?? 0, tier: item.tier ?? 0,
      mods: ids, tablet_limit: tabletLimit,
    }).then(list => {
      if (active) setActions(list);
    }).catch(reason => {
      if (active) setError(String(reason));
    });
    return () => { active = false; };
  }, [pool, rarity, item, ids, tabletLimit, unresolved]);

  const references = buildTargets(builds, item, pool);
  const reference = references.find(entry => entry.id === referenceId) ??
    references.reduce<(typeof references)[number] | undefined>((best, entry) => {
      const overlap = (targets: Set<string>) => ids.filter(id => targets.has(id)).length;
      return !best || overlap(entry.targets) > overlap(best.targets) ? entry : best;
    }, undefined);
  const targets = reference ? new Set([...reference.targets].filter(id => !ids.includes(id))) : null;
  const probability = (action: CraftAction) => chance(action, targets, !reference || tierOnly);
  const best = actions?.reduce<CraftAction | undefined>((current, candidate) => {
    if (!current) return candidate;
    const delta = (probability(candidate) ?? 0) - (probability(current) ?? 0);
    return delta > 0 || (delta === 0 && current.name.includes(" + ") && !candidate.name.includes(" + ")) ? candidate : current;
  }, undefined);
  const action = actions?.find(candidate => candidate.name === tool) ?? best;
  const outcome = action?.outcomes.find(candidate => candidate.id === result.split("\u001f")[0]);
  const selectedTier = result.split("\u001f")[1];
  const modifier = (id: string) => pool.modifiers.find(candidate => candidate.id === id);
  const priceColumn = actions?.some(entry => actionCost(entry.name, prices) !== undefined);
  const atlas = ["Tablet", "Waystone"].includes(item.item_class);
  const totalWeight = action?.outcomes.reduce((sum, entry) => sum + (entry.weight ?? 0), 0) ?? 0;
  const weighted = action?.chance != null && totalWeight > 0;

  return <>
    <details><summary>Исходный предмет</summary><pre className="whitespace-pre-wrap">{original}</pre></details>
    {item.item_class === "Tablet" && <label>Лимит свойств скрижали
      <select value={tabletLimit} onChange={event => { setTabletLimit(Number(event.target.value)); setHistory([]); }}>
        {(item.rarity === "Редкий" ? [3, 4] : [2, 3, 4]).map(limit => <option key={limit}>{limit}</option>)}
      </select>
    </label>}
    {!history.length && pool.matches.map((matches, index) => matches.length !== 1 &&
      <label key={index}>Уточни свойство «{item.affixes[index]}»
        <select value={choices[index] ?? ""} onChange={event => {
          const value = event.target.value;
          setChoices(current => ({ ...current, [index]: value }));
        }}>
          <option value="">Выберите свойство</option>
          {pool.modifiers.filter(entry => !matches.length || matches.includes(entry.id))
            .map(entry => <option key={entry.id} value={entry.id}>{sideName(entry.side)} · {entry.name}</option>)}
        </select>
      </label>)}
    {unresolved ? <p className="ported-info">Уточни свойства, чтобы исключить их группы из броска.</p> : <>
      <strong>Текущее состояние · {rarity}</strong>
      {[["PREFIX", "Префиксы"], ["SUFFIX", "Суффиксы"]].map(([side, label]) =>
        <p key={side}>{label} · {ids.map(modifier).filter(entry => entry?.side === side).map(entry => entry?.name).join("; ") || "—"}</p>)}
      {!!history.length && <details><summary>Шаги предпросмотра</summary>
        <ol>{history.map((step, index) => <li key={step.id}>{index + 1}. {step.description}</li>)}</ol>
        <button onClick={() => setHistory(current => current.slice(0, -1))}>Отменить последний шаг</button>
      </details>}
      {error && <p role="alert">{error}</p>}
      {!error && actions?.length === 0 && <p className="ported-info">Для добавления нового свойства нет доступных исходов.</p>}
      {action && <details open>
        <summary>Стоит ли докрафчивать?</summary>
        <label className="ported-check"><input type="checkbox" checked={tierOnly} onChange={event => setTierOnly(event.target.checked)} />Успех — только T1</label>
        {reference ? <>
          <label>Эталон эндгейм-билда<select value={references.some(entry => entry.id === referenceId) ? referenceId : ""}
            onChange={event => setReferenceId(event.target.value)}>
            <option value="">Подобрать автоматически</option>
            {references.map(entry => <option key={entry.id} value={entry.id}>{entry.build.name} · {entry.slot}</option>)}
          </select></label>
          <a href={reference.build.url} target="_blank" rel="noreferrer">{reference.build.name}</a>
          <p>Совпадают группы · {ids.filter(id => reference.targets.has(id)).map(id => modifier(id)?.name).join("; ") || "—"}</p>
          {targets?.size === 0 ? <p>Все распознанные целевые группы уже есть.</p>
            : <p>{probability(action) === null ? "Для расчёта нужны веса исходов этой базы." :
              `${action.name} · шанс на цель ${percent.format(probability(action)!)}`}</p>}
          <CraftEconomics key={`${history.length}:${action.name}:${reference.id}`} reference={reference.build}
            probability={probability(action)} estimatedCost={actionCost(action.name, prices)} />
        </> : <p className="ported-info">Добавь билд выбранного класса с подходящей экипировкой, чтобы рассчитать шансы по его свойствам.</p>}
      </details>}
      {!!actions?.length && <div className="ninja-table"><table>
        <thead><tr><th>Способ</th><th>{reference ? "Шанс на цель" : "Шанс на T1"}</th><th>Целей</th>
          {priceColumn && <th>Цена (Возв.)</th>}</tr></thead>
        <tbody>{actions.map(entry => {
          const value = probability(entry);
          return <tr key={entry.name}><td>{entry.name}</td><td>{value === null ? "—" : percent.format(value)}</td>
            <td>{entry.outcomes.filter(outcome => (!targets || targets.has(outcome.id)) &&
              (reference && !tierOnly || outcome.tiers.some(([tier]) => tier === 1))).length}</td>
            {priceColumn && <td>{actionCost(entry.name, prices)?.toFixed(2) ?? "—"}</td>}</tr>;
        })}</tbody>
      </table></div>}
      {action && <>
        <label>Способ крафта<select value={action.name} onChange={event => {
          setTool(event.target.value); setResult("");
        }}>{actions?.map(entry => <option key={entry.name}>{entry.name}</option>)}</select></label>
        <small>{action.chance === null ? "Для этого пула известны исходы, а их веса недоступны." :
          `Шанс добавить свойство T1 · ${percent.format(action.chance)}`}</small>
        <div className="ninja-table craft-outcome-table"><table>
          <thead><tr><th>Свойство</th><th>Тип</th>
            {weighted ? <th>Шанс</th> : !atlas && <th>Тиры</th>}</tr></thead>
          <tbody>{action.outcomes.map(entry => <tr key={entry.id}>
            <td>{entry.name}</td><td>{sideName(entry.side)}</td>
            {weighted ? <td>{percent.format((entry.weight ?? 0) / totalWeight)}</td>
              : !atlas && <td>{entry.tiers.map(([tier]) => `T${tier}`).join(", ")}</td>}
          </tr>)}</tbody>
        </table></div>
        <label>Выбери исход для предпросмотра<select value={result} onChange={event => setResult(event.target.value)}>
          <option value="">Выберите модификатор</option>
          {action.outcomes.flatMap(entry => entry.tiers.map(([tier, weight]) =>
            <option key={`${entry.id}:${tier}`} value={`${entry.id}\u001f${tier}`}>
              {entry.name} · {sideName(entry.side)}{atlas ? "" : ` · T${tier}`}{weighted ? ` · ${percent.format((weight ?? 0) / totalWeight)}` : ""}
            </option>))}
        </select></label>
        <button disabled={!outcome} onClick={() => {
          if (outcome) setHistory(current => [...current, { id: outcome.id, rarity: action.rarity,
            description: `${action.name} → ${outcome.name}${atlas ? "" : ` · T${selectedTier}`}` }]);
        }}>Посмотреть следующий шаг</button>
        <small>Предпросмотр применяет выбранный результат только к копии.{" "}
          <a href="https://beta.craftofexile.com/?game=poe2" target="_blank" rel="noreferrer">Craft of Exile</a>
        </small>
      </>}
    </>}
  </>;
}
