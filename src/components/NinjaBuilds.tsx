import { useEffect, useMemo, useState } from "react";
import { buildSearch, getNinjaBuilds, ninjaClasses, parseBuild, saveNinjaBuild,
  type NinjaClass, type NinjaBuild } from "../lib/ninja";
import { isTauriRuntime } from "../lib/tauri";

export function NinjaBuilds({ league, onBuilds, needed }: { league: string; onBuilds: (builds: NinjaBuild[]) => void; needed: boolean }) {
  const [chosen, setChosen] = useState<NinjaClass>("Warrior");
  const [opened, setOpened] = useState(false);
  const [visited, setVisited] = useState(false);
  return <details onToggle={event => {
    const open = event.currentTarget.open;
    setOpened(open);
    if (open) setVisited(true);
  }}>
    <summary>Эталонные билды poe.ninja · {ninjaClasses[chosen][0]}</summary>
    <div className="ported-screen ninja-builds">
      <strong>Эталонные билды poe.ninja</strong>
      <div className="ninja-classes">
        {(Object.keys(ninjaClasses) as NinjaClass[]).map(id =>
          <button key={id} aria-pressed={chosen === id} className={chosen === id ? "ported-primary" : ""}
            onClick={() => setChosen(id)}>{ninjaClasses[id][0]}</button>)}
      </div>
      {(needed || opened || visited) && <NinjaClassView key={`${league}:${chosen}`} league={league} chosen={chosen} onBuilds={onBuilds} />}
    </div>
  </details>;
}

function NinjaClassView({ league, chosen, onBuilds }: { league: string; chosen: NinjaClass; onBuilds: (builds: NinjaBuild[]) => void }) {
  const [data, setData] = useState<Awaited<ReturnType<typeof getNinjaBuilds>> | null>(null);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  const [overrides, setOverrides] = useState<{ dps?: number; ehp?: number }>({});

  useEffect(() => {
    let active = true;
    getNinjaBuilds(league, chosen).then(result => { if (active) setData(result); })
      .catch(reason => { if (active) setError(String(reason)); });
    return () => { active = false; };
  }, [league, chosen]);

  const comparable = useMemo(() => [...new Map([...(data?.preset ?? []), ...(data?.local ?? [])]
    .map(build => [build.url, build])).values()].filter(build => build.dps && build.ehp), [data]);
  const score = (build: NinjaBuild) => (build.dps ?? 0) * (build.ehp ?? 0);
  const ranked = comparable.sort((a, b) => score(b) - score(a) || b.level - a.level || a.name.localeCompare(b.name));
  const top = ranked.slice(0, 5);
  const suggestion = (metric: "dps" | "ehp") => top.length ? Math.floor(Math.min(...top.map(build => build[metric]!))) : 0;
  const average = (metric: "dps" | "ehp") => ranked.length
    ? Math.ceil(ranked.reduce((sum, build) => sum + build[metric]!, 0) / ranked.length) : 0;
  const minDps = overrides.dps ?? suggestion("dps");
  const minEhp = overrides.ehp ?? suggestion("ehp");
  const missing = data?.local.filter(build => !build.dps || !build.ehp).length ?? 0;
  const shown = useMemo(() => ranked.filter(build => build.dps! >= minDps && build.ehp! >= minEhp), [ranked, minDps, minEhp]);
  useEffect(() => { onBuilds(shown); }, [onBuilds, shown]);

  async function submit(fields: FormData) {
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      if (!isTauriRuntime()) throw new Error("Импорт билдов доступен в окне Tauri.");
      const build = await parseBuild(String(fields.get("profile")), String(fields.get("export")), league, chosen,
        Number(fields.get("dps")), Number(fields.get("ehp")));
      await saveNinjaBuild(league, build);
      setData(await getNinjaBuilds(league, chosen));
      setFeedback(`Билд ${build.name} сохранён на этом компьютере.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <small>{ninjaClasses[chosen][0]} · {league} · уровень 95+</small>
    {data?.reviewed && <small>Готовая подборка проверена {data.reviewed.split("-").reverse().join(".")}.</small>}
    <details>
      <summary>Добавить билд в подборку</summary>
      <a href={buildSearch(league, chosen, average("dps"), average("ehp"))} target="_blank" rel="noreferrer">Открыть персонажей на poe.ninja</a>
      {ranked.length > 0 && <small>Пороги в ссылке по средним из подборки · билдов {ranked.length} ·
        DPS ≥ {average("dps").toLocaleString("ru-RU")} · эффективное здоровье ≥ {average("ehp").toLocaleString("ru-RU")}.</small>}
      <p>Скопируй ссылку и код PoB из профиля персонажа 95+. Если в коде нет DPS или EHP, укажи их с профиля.</p>
      <form onSubmit={event => { event.preventDefault(); void submit(new FormData(event.currentTarget)); }}>
        <label>Ссылка на персонажа<input name="profile" required /></label>
        <label>Код Path of Building<textarea name="export" required /></label>
        <label>DPS с профиля · необязательно<input type="number" name="dps" min="0" step="any" /></label>
        <label>EHP с профиля · необязательно<input type="number" name="ehp" min="0" step="any" /></label>
        <button disabled={busy}>Добавить билд</button>
      </form>
      {missing > 0 && <small>Добавленные билды без DPS или эффективного здоровья пока вне рейтинга · {missing}.</small>}
    </details>
    {error && <p role="alert">{error}</p>}
    {feedback && <p role="status">{feedback}</p>}
    <details>
      <summary>Фильтры урона и выживаемости</summary>
      {top.length > 0 && <small>Рекомендация по лучшим билдам этого класса и лиги · {top.length} в выборке.</small>}
      {Object.keys(overrides).length > 0 && <button onClick={() => setOverrides({})}>Вернуть рекомендованные пороги</button>}
      <label>Минимальный DPS<input type="number" min="0" value={minDps} onChange={event =>
        setOverrides(current => ({ ...current, dps: Math.max(0, Number(event.target.value)) }))} /></label>
      <label>Минимальное эффективное здоровье<input type="number" min="0" value={minEhp} onChange={event =>
        setOverrides(current => ({ ...current, ehp: Math.max(0, Number(event.target.value)) }))} /></label>
    </details>
    {shown.length > 0 && shown.length < ranked.length && <small>По порогам DPS и эффективного здоровья показано {shown.length} из {ranked.length}.</small>}
    {shown.length > 0 ? <div className="ninja-table">
      <table>
        <thead><tr>{["Персонаж", "Подкласс", "Уровень", "DPS", "Эффективное здоровье", "Источник", "Профиль"]
          .map(title => <th key={title}>{title}</th>)}</tr></thead>
        <tbody>{shown.map(build => <tr key={build.url}>
          <td>{build.name}</td><td>{build.ascendancy}</td><td>{build.level}</td>
          <td>{build.dps?.toLocaleString("ru-RU")}</td><td>{build.ehp?.toLocaleString("ru-RU")}</td>
          <td>{data?.local.some(entry => entry.url === build.url) ? "Добавлен вручную" : "Готовая подборка"}</td>
          <td><a href={build.url} target="_blank" rel="noreferrer">Открыть</a></td>
        </tr>)}</tbody>
      </table>
    </div> : data && <p className="ported-info">{ranked.length
      ? "Ни один билд не проходит заданные пороги DPS и эффективного здоровья."
      : "Для этого класса и лиги пока нет эталонных билдов с обеими метриками."}</p>}
  </>;
}
