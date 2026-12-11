import { useEffect, useState } from "react";
import { LayoutGrid } from "lucide-react";
import { TradeOverlayImport } from "./TradeOverlayImport";
import { bookmarkCategories, bookmarkModes, bookmarkTradeLink, type BookmarkMode } from "../lib/tradeBookmarks";

const rows = bookmarkCategories.flatMap(group => [
  { key: group.id, group, title: `Все базы · ${group.name}`, base: undefined },
  ...group.bases.map(base => ({ key: `${group.id}:${base[1]}`, group, title: base[0], base })),
]);

function itemIcon(path: string) {
  return `https://cdn.poe2db.tw/image/Art/2DItems/${path}.webp`;
}

function categoryIcon(group: typeof bookmarkCategories[number]) {
  return itemIcon("iconPath" in group ? group.iconPath : group.bases[0][2]);
}

function searchKey(value: string) {
  return value.toLocaleLowerCase("ru-RU").replaceAll("ё", "е").trim();
}

export function TradeBookmarksView({ league, canTrade, active }: {
  league: string; canTrade: boolean; active: boolean;
}) {
  const [mode, setMode] = useState<BookmarkMode>("normal");
  const [category, setCategory] = useState("");
  const [minimum, setMinimum] = useState("75");
  const [search, setSearch] = useState("");
  const [result, setResult] = useState<{ key: string; links: Map<string, [string, string]>; error?: string }>();
  const level = Number(minimum);
  const validLevel = Number.isInteger(level) && level >= 1 && level <= 100;
  const request = JSON.stringify([league, mode, category, level]);
  const groups = bookmarkCategories.filter(group => mode !== "socketed" || group.sockets);

  useEffect(() => {
    if (!active || !canTrade || !validLevel) return;
    let current = true;
    const candidates = rows.filter(row => (!category || row.group.id === category) && (mode !== "socketed" || row.group.sockets));
    Promise.all(candidates.map(async row => {
      const links: [string, string] = await Promise.all([
        bookmarkTradeLink(league, row.group.id, mode, level, "ru", row.base),
        bookmarkTradeLink(league, row.group.id, mode, level, "en", row.base),
      ]);
      return [row.key, links] as const;
    })).then(entries => {
      if (current) setResult({ key: request, links: new Map(entries) });
    }).catch(() => {
      if (current) setResult({ key: request, links: new Map(), error: "Не удалось создать ссылки для трейда." });
    });
    return () => { current = false; };
  }, [active, canTrade, category, league, level, mode, request, validLevel]);

  const query = searchKey(search);
  const ready = canTrade && validLevel && result?.key === request ? result : null;
  const visible = rows.filter(row =>
    (!category || row.group.id === category) && (mode !== "socketed" || row.group.sockets) &&
    searchKey([row.title, row.base?.[1], row.group.name, row.base?.[3]].filter(Boolean).join(" ")).includes(query));

  return <section className="ported-screen">
    <p>Готовые поиски баз для лиги <strong>{league}</strong>.</p>
    <TradeOverlayImport />
    {!canTrade && <p className="ported-info">Выбери действующую торговую лигу, чтобы открыть поиски.</p>}
    <div className="bookmark-filters">
      <label>Тип базы<select value={mode} onChange={event => {
        const next = event.target.value as BookmarkMode;
        if (next === "socketed" && !bookmarkCategories.find(group => group.id === category)?.sockets) setCategory("");
        setMode(next);
      }}>
        {bookmarkModes.map(value => <option key={value.id} value={value.id}>{value.label}</option>)}
      </select></label>
      <label>Мин. уровень предмета<input type="number" min={1} max={100} value={minimum}
        onChange={event => setMinimum(event.target.value)} /></label>
      <label>Поиск по базам<input type="search" value={search} placeholder="Название или свойство базы"
        onChange={event => setSearch(event.target.value)} /></label>
    </div>
    <fieldset className="bookmark-category-filter">
      <legend>Категория</legend>
      <div className="bookmark-category-options">
        <label>
          <input type="radio" name="bookmark-category" checked={!category} onChange={() => setCategory("")} />
          <span><LayoutGrid size={18} aria-hidden="true" />Все категории</span>
        </label>
        {groups.map(group => <label key={group.id}>
          <input type="radio" name="bookmark-category" checked={category === group.id} onChange={() => setCategory(group.id)} />
          <span><img src={categoryIcon(group)} alt="" width={24} height={24} />{group.name}</span>
        </label>)}
      </div>
    </fieldset>
    {!validLevel && <p role="status">Укажи целый уровень предмета от 1 до 100.</p>}
    {ready?.error && <p role="alert">{ready.error}</p>}
    {canTrade && validLevel && !ready && <p role="status">Готовлю ссылки…</p>}
    {!visible.length && <p className="ported-info">Подходящих баз не найдено.</p>}
    <ul className="bookmark-results">
      {visible.map(row => {
        const links = ready?.links.get(row.key);
        return <li key={row.key}>
          <div className="bookmark-base">
            <img className="bookmark-base-icon" src={row.base ? itemIcon(row.base[2]) : categoryIcon(row.group)}
              alt="" width={40} height={40} loading="lazy" decoding="async" />
            <div>
              <strong>{row.title}</strong>
              {row.base && <small>{row.base[1]} · {row.group.name}</small>}
            </div>
          </div>
          {row.base && <p className="bookmark-description">{row.base[3]}</p>}
          {links && <div className="bookmark-languages">
            <a href={links[0]} aria-label={`Русский трейд · ${row.title}`} target="_blank" rel="noreferrer">RU</a>
            <a href={links[1]} aria-label={`Английский трейд · ${row.title}`} target="_blank" rel="noreferrer">EN</a>
          </div>}
        </li>;
      })}
    </ul>
  </section>;
}
