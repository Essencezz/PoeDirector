import { useEffect, useMemo, useState } from "react";
import {
  Anvil, Bomb, BowArrow, Crown, Crosshair, Droplet, Eye, EyeOff, Feather, Flame, Focus, Footprints,
  Gem, Ghost, Hammer, Hand, Layers, Leaf, Moon, Mountain, Orbit, PawPrint, Shield, ShieldCheck,
  Skull, Sparkles, Sword, Swords, Target, Timer, Trees, Users, Waypoints, Wind, Zap, type LucideIcon,
} from "lucide-react";
import { buildSearch, getNinjaBuilds, ninjaClasses, parseBuild, saveNinjaBuild,
  type NinjaAscendancy, type NinjaClass, type NinjaBuild } from "../lib/ninja";
import { isTauriRuntime } from "../lib/tauri";

const classIcons: Record<NinjaClass, LucideIcon> = {
  Warrior: Shield, Ranger: BowArrow, Witch: Skull, Sorceress: Zap, Mercenary: Target,
  Monk: Hand, Huntress: Feather, Druid: Trees, Duelist: Swords, Shadow: EyeOff,
};

const ascendancyIcons: Record<NinjaAscendancy, LucideIcon> = {
  Titan: Mountain, Warbringer: Hammer, "Smith of Kitava": Anvil,
  Deadeye: Crosshair, Pathfinder: Footprints,
  Infernalist: Flame, "Blood Mage": Droplet, Lich: Crown, "Abyssal Lich": Ghost,
  Stormweaver: Wind, Chronomancer: Timer, "Disciple of Varashta": Orbit,
  Witchhunter: Focus, "Gemling Legionnaire": Gem, Tactician: Users,
  Invoker: Sparkles, "Acolyte of Chayula": Moon, "Martial Artist": Hand,
  Amazon: Sword, Ritualist: Waypoints, "Spirit Walker": PawPrint,
  Oracle: Eye, Shaman: Leaf, Knight: ShieldCheck, "Master-at-Arms": Swords,
  Assassin: EyeOff, Infiltrator: Bomb,
};

export function NinjaBuilds({ league, onBuilds, needed }: { league: string; onBuilds: (builds: NinjaBuild[]) => void; needed: boolean }) {
  const [chosen, setChosen] = useState<NinjaClass>("Warrior");
  const [ascendancy, setAscendancy] = useState<NinjaAscendancy>();
  const [opened, setOpened] = useState(false);
  const [visited, setVisited] = useState(false);
  const [label, ...ascendancies] = ninjaClasses[chosen];
  return <details onToggle={event => {
    const open = event.currentTarget.open;
    setOpened(open);
    if (open) setVisited(true);
  }}>
    <summary>Эталонные билды poe.ninja · {ascendancy ?? label}</summary>
    <div className="ported-screen ninja-builds">
      <div className="ninja-classes" role="group" aria-label="Класс">
        {(Object.keys(ninjaClasses) as NinjaClass[]).map(id => {
          const Icon = classIcons[id];
          return <button key={id} type="button" aria-pressed={chosen === id} onClick={() => {
            if (chosen === id) return;
            setAscendancy(undefined);
            setChosen(id);
          }}><Icon size={18} aria-hidden="true" /><span>{ninjaClasses[id][0]}</span></button>;
        })}
      </div>
      <div className="ninja-ascendancy-picker">
        <strong id="ninja-ascendancy-label">Восхождение</strong>
        <div className="ninja-ascendancies" role="group" aria-labelledby="ninja-ascendancy-label">
          <button type="button" aria-pressed={!ascendancy} onClick={() => setAscendancy(undefined)}>
            <Layers size={17} aria-hidden="true" /><span>Все восхождения</span>
          </button>
          {ascendancies.map(name => {
            const Icon = ascendancyIcons[name];
            return <button type="button" key={name} aria-pressed={ascendancy === name} onClick={() => setAscendancy(name)}>
              <Icon size={17} aria-hidden="true" /><span>{name}</span>
            </button>;
          })}
        </div>
      </div>
      {(needed || opened || visited) && <NinjaClassView key={`${league}:${chosen}:${ascendancy ?? ""}`}
        league={league} chosen={chosen} ascendancy={ascendancy} onBuilds={onBuilds} />}
    </div>
  </details>;
}

function NinjaClassView({ league, chosen, ascendancy, onBuilds }: {
  league: string; chosen: NinjaClass; ascendancy?: NinjaAscendancy; onBuilds: (builds: NinjaBuild[]) => void;
}) {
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

  const ranked = useMemo(() => {
    const builds = new Map([...(data?.preset ?? []), ...(data?.local ?? [])].map(build => [build.url, build]));
    const score = (build: NinjaBuild) => (build.dps ?? 0) * (build.ehp ?? 0);
    return [...builds.values()].filter(build => (!ascendancy || build.ascendancy === ascendancy) && build.dps && build.ehp)
      .sort((a, b) => score(b) - score(a) || b.level - a.level || a.name.localeCompare(b.name));
  }, [data, ascendancy]);
  const top = ranked.slice(0, 5);
  const suggestion = (metric: "dps" | "ehp") => top.length ? Math.floor(Math.min(...top.map(build => build[metric]!))) : 0;
  const average = (metric: "dps" | "ehp") => ranked.length
    ? Math.ceil(ranked.reduce((sum, build) => sum + build[metric]!, 0) / ranked.length) : 0;
  const minDps = overrides.dps ?? suggestion("dps");
  const minEhp = overrides.ehp ?? suggestion("ehp");
  const missing = data?.local.filter(build => (!ascendancy || build.ascendancy === ascendancy) && (!build.dps || !build.ehp)).length ?? 0;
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
      if (ascendancy && build.ascendancy !== ascendancy) throw new Error("Восхождение в экспорте отличается от выбранного.");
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
    <small>{ninjaClasses[chosen][0]}{ascendancy && ` · ${ascendancy}`} · {league} · уровень 95+</small>
    {data?.reviewed && <small>Готовая подборка проверена {data.reviewed.split("-").reverse().join(".")}.</small>}
    <div className="ninja-search">
      <a href={buildSearch(league, chosen, average("dps"), average("ehp"), ascendancy)} target="_blank" rel="noreferrer">Открыть персонажей на poe.ninja</a>
      {ranked.length > 0 && <small>Пороги в ссылке по средним из подборки · билдов {ranked.length} ·
        DPS ≥ {average("dps").toLocaleString("ru-RU")} · эффективное здоровье ≥ {average("ehp").toLocaleString("ru-RU")}.</small>}
    </div>
    <details>
      <summary>Добавить билд в подборку</summary>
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
      {top.length > 0 && <small>Рекомендация по лучшим билдам в подборке · {top.length} в выборке.</small>}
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
      : "Для этого выбора пока нет эталонных билдов с обеими метриками."}</p>}
  </>;
}
