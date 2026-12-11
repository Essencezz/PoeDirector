import { ChevronDown, X } from "lucide-react";
import { useEffect, useId, useRef, useState } from "react";
import { skillKey } from "../lib/ninja";

type SkillOption = { name: string; count?: number };

export function MainSkillPicker({ suggested, catalog, value, onChange }: {
  suggested: SkillOption[];
  catalog: string[];
  value: string;
  onChange: (skill: string) => void;
}) {
  const id = useId();
  const input = useRef<HTMLInputElement>(null);
  const [open, setOpen] = useState(false);
  const [draft, setDraft] = useState<string | null>(null);
  const [highlight, setHighlight] = useState(-1);
  const typed = draft?.trim() ?? "";
  const query = skillKey(typed);
  const matches = (name: string) => skillKey(name).includes(query);
  const preferred = suggested.filter(option => matches(option.name));
  const other = catalog.filter(matches);
  const exact = preferred.some(option => skillKey(option.name) === query) ||
    other.some(name => skillKey(name) === query);
  const entries: SkillOption[] = [
    ...(!query ? [{ name: "" }] : []),
    ...preferred,
    ...other.map(name => ({ name })),
    ...(query && !exact ? [{ name: typed }] : []),
  ];
  const active = open && highlight >= 0 && highlight < entries.length ? highlight : -1;

  useEffect(() => {
    if (active >= 0) document.getElementById(`${id}-option-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [active, id]);

  function close() {
    setOpen(false);
    setDraft(null);
    setHighlight(-1);
  }

  function choose(name: string) {
    onChange(name);
    close();
  }

  return <div className="ninja-skill-picker">
    <label htmlFor={id}>Основное умение</label>
    <div className="ninja-skill-field">
      <input id={id} ref={input} role="combobox" aria-autocomplete="list" aria-expanded={open}
        aria-controls={open ? `${id}-list` : undefined}
        aria-activedescendant={active >= 0 ? `${id}-option-${active}` : undefined}
        autoComplete="off" maxLength={100} value={draft ?? value} placeholder="Все умения · поиск по названию"
        onFocus={event => { setOpen(true); event.currentTarget.select(); }}
        onClick={() => setOpen(true)} onBlur={close}
        onChange={event => { setDraft(event.target.value); setHighlight(-1); setOpen(true); }}
        onKeyDown={event => {
          if (event.key === "Escape" && open) {
            event.preventDefault();
            close();
          } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            setOpen(true);
            setHighlight(event.key === "ArrowDown"
              ? Math.min(active + 1, entries.length - 1)
              : active > 0 ? active - 1 : entries.length - 1);
          } else if (event.key === "Enter" && open && entries.length) {
            event.preventDefault();
            if (active >= 0) choose(entries[active].name);
            else if (!query) choose(draft === null ? value : "");
            else choose(entries.find(option => skillKey(option.name) === query)?.name ?? entries[0].name);
          }
        }} />
      {(value || draft) ? <button type="button" aria-label="Сбросить фильтр по умению"
        onMouseDown={event => event.preventDefault()} onClick={() => choose("")}><X size={16} aria-hidden="true" /></button>
        : <button type="button" aria-label={open ? "Скрыть список умений" : "Открыть список умений"}
          onMouseDown={event => event.preventDefault()} onClick={() => {
            if (open) close();
            else { input.current?.focus(); setOpen(true); }
          }}><ChevronDown size={16} aria-hidden="true" /></button>}
    </div>
    {open && <ul id={`${id}-list`} role="listbox" aria-label="Умения PoE 2" className="dropdown-panel ninja-skill-options">
      {entries.map((option, index) => {
        const custom = query && !exact && index === entries.length - 1;
        return <li key={option.name} id={`${id}-option-${index}`} role="option"
          aria-selected={skillKey(value) === skillKey(option.name)} data-highlighted={active === index}
          onMouseDown={event => event.preventDefault()} onClick={() => choose(option.name)}>
          <span>{custom ? `Использовать «${option.name}»` : option.name || "Все умения"}</span>
          {!!option.count && <small>{option.count} в подборке</small>}
        </li>;
      })}
    </ul>}
  </div>;
}
