import { useEffect, useState } from "react";
import { categories, makeTradeUrl, tradeBaseLabels, tradeStatLabels, tradeSuggestions } from "../lib/trade";

export function TradeView({ league }: { league: string }) {
  const [category, setCategory] = useState("");
  const [base, setBase] = useState("");
  const [properties, setProperties] = useState("");
  const [link, setLink] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [focused, setFocused] = useState<"base" | "stat" | null>(null);
  const [suggestions, setSuggestions] = useState<typeof tradeStatLabels>([]);
  const line = properties.split("\n").at(-1) ?? "";
  const query = (focused === "base" ? base : line).trim().toLowerCase();

  useEffect(() => {
    setSuggestions([]);
    if (!focused || query.length < 2 || query.includes("[") || query.includes("|")) return;
    let current = true;
    const timer = window.setTimeout(async () => {
      const russian = /[\u0400-\u04ff]/.test(query);
      const options = focused === "base" ? await tradeSuggestions(russian, true)
        : (await Promise.all([tradeSuggestions(russian, false), tradeSuggestions(russian, true)]))
          .flatMap((entries, index) => index ? entries.filter(entry => entry.group === "Уникальный предмет") : entries);
      if (current) setSuggestions(options);
    }, 180);
    return () => { current = false; window.clearTimeout(timer); };
  }, [focused, query]);

  const local = focused === "base" ? tradeBaseLabels.map(label => ({ label, insert: label, group: "" })) : tradeStatLabels;
  const options = query.length >= 2 && !query.includes("[") && !query.includes("|")
    ? [...new Map([...local, ...suggestions].filter(option => option.label.toLowerCase().includes(query))
        .map(option => [option.insert, option])).values()].slice(0, 25) : [];
  function choose(value: string) {
    if (focused === "base") setBase(value);
    else setProperties(previous => previous.slice(0, previous.lastIndexOf("\n") + 1) + value);
    setFocused(null);
  }

  async function submit() {
    setBusy(true);
    setLink("");
    setError("");
    try {
      setLink(await makeTradeUrl(league, category, base, properties));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  const optionList = options.length > 0 && <div className="dropdown-panel trade-options" aria-label="Подсказки">
    {options.map(option => <button key={option.insert} type="button" onClick={() => choose(option.insert)}>
      {option.label}{option.group && <small> · {option.group}</small>}</button>)}
  </div>;

  return <details>
    <summary>Составить поиск предмета</summary>
    <form onBlur={event => {
      if (!event.currentTarget.contains(event.relatedTarget)) setFocused(null);
    }} onKeyDown={event => {
      if (event.key === "Escape") setFocused(null);
    }} onSubmit={event => { event.preventDefault(); void submit(); }}>
      <label>Тип предмета<select onFocus={() => setFocused(null)} value={category} onChange={event => setCategory(event.target.value)}>
        {categories.map(([label, value]) => <option key={label} value={value}>{label}</option>)}
      </select></label>
      <div className="trade-option-field">
        <label>База или уникальный предмет · необязательно
          <input value={base} autoComplete="off" placeholder="Например, золотое кольцо или Gold Ring"
            onFocus={() => setFocused("base")} onChange={event => { setBase(event.target.value); setFocused("base"); }} />
        </label>
        {focused === "base" && optionList}
      </div>
      <div className="trade-option-field">
        <label>Свойства · необязательно
          <textarea placeholder="Например, максимум здоровья"
            onFocus={() => setFocused("stat")} value={properties}
            onChange={event => { setProperties(event.target.value); setFocused("stat"); }} />
        </label>
        {focused === "stat" && optionList}
      </div>
      <small>По одному свойству на строку. Можно указать только название или добавить число, например здоровье80.</small>
      <button onFocus={() => setFocused(null)} disabled={busy}>Создать ссылку</button>
    </form>
    {error && <p role="alert">{error}</p>}
    {link && <div className="trade-result">
      <a href={link} target="_blank" rel="noreferrer">Открыть результаты на PoE 2 Trade</a>
      <code>{link}</code>
    </div>}
  </details>;
}
