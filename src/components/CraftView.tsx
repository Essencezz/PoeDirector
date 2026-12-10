import type { NinjaBuild } from "../lib/ninja";
import { NinjaBuilds } from "./NinjaBuilds";
import { CraftSimulator } from "./CraftSimulator";
import { useEffect, useState } from "react";
import { isTauriRuntime, parseCraftItem, type CraftItem, type CraftPool, getCraftPrices } from "../lib/tauri";

export function CraftView({ league, refreshNonce, referenceRevision, active }: {
  league: string; refreshNonce: number; referenceRevision: number; active: boolean;
}) {
  const [builds, setBuilds] = useState<NinjaBuild[]>([]);
  const [prices, setPrices] = useState<Record<string, number>>({});
  useEffect(() => {
    if (!active) return;
    let current = true;
    if (isTauriRuntime()) {
      getCraftPrices(league).then(result => { if (current) setPrices(result); }).catch(() => {});
    }
    return () => { current = false; };
  }, [active, league, refreshNonce]);
  const [text, setText] = useState("");
  const [parsed, setParsed] = useState<{ item: CraftItem; pools: CraftPool[]; original: string } | null>(null);
  const item = parsed?.item;
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit() {
    setParsed(null);
    setError("");
    if (!isTauriRuntime()) {
      setError("Разбор предметов доступен в окне Tauri.");
      return;
    }
    setBusy(true);
    try {
      const [item, pools] = await parseCraftItem(text);
      setParsed({ item, pools, original: text });
    } catch (reason) {
      setError(String(reason));
    } finally {
      setBusy(false);
    }
  }

  return <div className="ported-screen">
    <form className="craft-input-form" onSubmit={event => { event.preventDefault(); void submit(); }}>
      <label>Текст предмета из игры
        <textarea value={text} onChange={event => setText(event.target.value)}
          placeholder="В игре наведи курсор на предмет, нажми Ctrl+C и вставь текст сюда." />
      </label>
      <button type="submit" className="ported-primary" disabled={busy}>Разобрать предмет</button>
    </form>
    <NinjaBuilds league={league} referenceRevision={referenceRevision} onBuilds={setBuilds} needed={!!item && active} />
    {error && <p role="alert">{error}</p>}
    {item && parsed && <>
      <p>{item.name} · {item.rarity}{item.level && ` · уровень предмета ${item.level}`}{item.tier && ` · тир ${item.tier}`}</p>
      {item.blocked ? <p className="ported-info">Для этого предмета обычные сферы крафта недоступны.</p> :
        <CraftSimulator item={item} pools={parsed.pools} original={parsed.original} builds={builds} prices={prices} />}
    </>}
  </div>;
}
