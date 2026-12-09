import { useRef, useState } from "react";
import type { CurrencyOption } from "../lib/tauri";

export function CurrencyPicker({ options, value, onChange }: {
  options: CurrencyOption[]; value: string; onChange: (id: string) => void;
}) {
  const [opened, setOpened] = useState(false);
  const [query, setQuery] = useState("");
  const details = useRef<HTMLDetailsElement>(null);
  const search = useRef<HTMLInputElement>(null);
  const summary = useRef<HTMLElement>(null);
  const selected = options.find(option => option.id === value);
  const label = "Конечная валюта расчёта";
  const needle = query.trim().toLowerCase();
  const visible = opened ? options.filter(option => option.name.toLowerCase().includes(needle)).slice(0, 100) : [];
  function show(option: CurrencyOption) {
    return <>{option.icon && <img src={option.icon} alt="" loading="lazy" />}<span>{option.name}</span></>;
  }
  return <div className="currency-picker">
    <div>{label}</div>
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
      <div className="currency-picker-panel">
        <input ref={search} type="search" aria-label="Поиск валюты" placeholder="Поиск валюты"
          value={query} onChange={event => setQuery(event.target.value)} />
        <div className="currency-picker-options">
          {visible.map(option => <button key={option.id} type="button" aria-pressed={option.id === value}
            onClick={() => {
              onChange(option.id);
              if (details.current) details.current.open = false;
              summary.current?.focus();
            }}>{show(option)}</button>)}
        </div>
      </div>
    </details>
  </div>;
}
