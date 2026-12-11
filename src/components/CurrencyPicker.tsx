import { Star } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { getFlipFavorites, setFlipFavorite, type CurrencyOption } from "../lib/tauri";

export function CurrencyPicker({ options, value, onChange }: {
  options: CurrencyOption[]; value: string; onChange: (id: string) => void;
}) {
  const [opened, setOpened] = useState(false);
  const [query, setQuery] = useState("");
  const [favorites, setFavorites] = useState<Set<string> | null>(null);
  const [saving, setSaving] = useState(false);
  const [favoriteError, setFavoriteError] = useState("");
  const details = useRef<HTMLDetailsElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const summary = useRef<HTMLElement>(null);
  const selected = options.find(option => option.id === value);
  const label = "Конечная валюта расчёта";
  const needle = query.trim().toLowerCase();
  const visible = opened ? options
    .filter(option => option.name.toLowerCase().includes(needle))
    .sort((a, b) => Number(favorites?.has(b.id) ?? false) - Number(favorites?.has(a.id) ?? false))
    .slice(0, 100) : [];

  useEffect(() => {
    let active = true;
    getFlipFavorites().then(ids => {
      if (active) setFavorites(new Set(ids));
    }).catch(() => {
      if (active) setFavoriteError("Не удалось загрузить избранные валюты.");
    });
    return () => { active = false; };
  }, []);

  async function toggleFavorite(id: string) {
    if (!favorites || saving) return;
    setSaving(true);
    setFavoriteError("");
    try {
      setFavorites(new Set(await setFlipFavorite(id, !favorites.has(id))));
    } catch {
      setFavoriteError("Не удалось сохранить избранные валюты.");
    } finally {
      setSaving(false);
    }
  }

  function favoriteButton(option: CurrencyOption) {
    const marked = favorites?.has(option.id) ?? false;
    const name = `${marked ? "Убрать из избранного" : "Добавить в избранное"}: ${option.name}`;
    return <button className="currency-picker-star" type="button" aria-pressed={marked}
      aria-label={name} title={name} disabled={!favorites || saving}
      onClick={() => void toggleFavorite(option.id)}>
      <Star size={16} fill={marked ? "currentColor" : "none"} aria-hidden="true" />
    </button>;
  }
  function show(option: CurrencyOption) {
    return <>{option.icon && <img src={option.icon} alt="" loading="lazy" />}<span>{option.name}</span></>;
  }
  return <div className="currency-picker">
    <div className="currency-picker-label">{label}</div>
    <div className="currency-picker-control">
      <details ref={details} onToggle={event => {
        const open = event.currentTarget.open;
        setOpened(open);
        if (open) {
          setQuery("");
          requestAnimationFrame(() => search.current?.focus());
        }
      }} onKeyDown={event => {
        if (event.key === "Escape" && details.current?.open) {
          details.current.open = false;
          summary.current?.focus();
        }
      }}>
        <summary ref={summary} aria-label={label}>{selected ? show(selected) : "Выберите валюту"}</summary>
        <div className="dropdown-panel currency-picker-panel">
          <input ref={search} type="search" aria-label="Поиск валюты" placeholder="Поиск валюты"
            value={query} onChange={event => setQuery(event.target.value)} />
          <div className="currency-picker-options">
            {visible.map(option => <div key={option.id} className="currency-picker-option">
              <button className="currency-picker-choice" type="button" aria-pressed={option.id === value}
                onClick={() => {
                  onChange(option.id);
                  if (details.current) details.current.open = false;
                  summary.current?.focus();
                }}>{show(option)}</button>
              {favoriteButton(option)}
            </div>)}
          </div>
        </div>
      </details>
      {selected && favoriteButton(selected)}
    </div>
    {favoriteError && <p role="status">{favoriteError}</p>}
  </div>;
}
