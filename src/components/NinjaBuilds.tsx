import { useEffect, useMemo, useState } from "react";
import {
  Anvil, Bomb, BowArrow, Crown, Crosshair, Droplet, ExternalLink, Eye, EyeOff, Feather, Flame, Focus, Footprints,
  Gem, Ghost, Hammer, Hand, Layers, Leaf, Moon, Mountain, Orbit, PawPrint, Shield, ShieldCheck,
  Skull, Sparkles, Sword, Swords, Target, Timer, Trees, Users, Waypoints, Wind, Zap, type LucideIcon,
} from "lucide-react";
import { buildSearch, chooseReferenceBuilds, getNinjaBuilds, listMainSkills, ninjaClasses, parseBuild, saveNinjaBuild, skillKey,
  type NinjaAscendancy, type NinjaClass, type NinjaBuild } from "../lib/ninja";
import { isTauriRuntime } from "../lib/tauri";
import activeSkills from "../assets/poe2-active-skills.json";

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

export function NinjaBuilds({ league, referenceRevision, onBuilds, needed }: {
  league: string; referenceRevision: number; onBuilds: (builds: NinjaBuild[]) => void; needed: boolean;
}) {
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
        league={league} chosen={chosen} ascendancy={ascendancy} referenceRevision={referenceRevision} onBuilds={onBuilds} />}
    </div>
  </details>;
}

function NinjaClassView({ league, chosen, ascendancy, referenceRevision, onBuilds }: {
  league: string; chosen: NinjaClass; ascendancy?: NinjaAscendancy; referenceRevision: number;
  onBuilds: (builds: NinjaBuild[]) => void;
}) {
  const [data, setData] = useState<Awaited<ReturnType<typeof getNinjaBuilds>> | null>(null);
  const [error, setError] = useState("");
  const [feedback, setFeedback] = useState("");
  const [busy, setBusy] = useState(false);
  const [skillOption, setSkillOption] = useState("");
  const [customSkill, setCustomSkill] = useState("");
  const [skillQuery, setSkillQuery] = useState("");

  useEffect(() => {
    let active = true;
    getNinjaBuilds(league, chosen, ascendancy).then(result => { if (active) setData(result); })
      .catch(reason => { if (active) setError(String(reason)); });
    return () => { active = false; };
  }, [league, chosen, ascendancy, referenceRevision]);

  const skills = useMemo(() =>
    listMainSkills([...(data?.preset ?? []), ...(data?.local ?? [])], data?.suggestions ?? []), [data]);
  const catalogSkills = useMemo(() => {
    const suggested = new Set(skills.map(item => skillKey(item.name)));
    return activeSkills.filter(name => !suggested.has(skillKey(name)));
  }, [skills]);
  const manualSkill = customSkill.trim();
  const skill = skillOption === "custom" ? manualSkill
    : skills.find(item => skillKey(item.name) === skillOption)?.name ?? catalogSkills.find(name => skillKey(name) === skillOption);
  const query = skillKey(skillQuery);
  const matches = (name: string) => skillKey(name).includes(query) || skillKey(name) === skillOption;
  const matchingSuggestions = skills.filter(item => matches(item.name));
  const matchingCatalog = catalogSkills.filter(matches);
  const ranked = useMemo(() => {
    const local = data?.local.filter(build => !skill || skillKey(build.mainSkill) === skillKey(skill)) ?? [];
    const builds = new Map([...chooseReferenceBuilds(data?.preset ?? [], skill), ...local].map(build => [build.url, build]));
    return [...builds.values()].filter(build => build.dps && build.ehp);
  }, [data, skill]);
  const average = (metric: "dps" | "ehp") => ranked.length
    ? Math.ceil(ranked.reduce((sum, build) => sum + build[metric]!, 0) / ranked.length) : 0;
  const averageDps = average("dps");
  const averageEhp = average("ehp");
  const missing = data?.local.filter(build => !build.dps || !build.ehp).length ?? 0;
  useEffect(() => { onBuilds(ranked); }, [onBuilds, ranked]);

  async function submit(fields: FormData) {
    setBusy(true);
    setError("");
    setFeedback("");
    try {
      if (!isTauriRuntime()) throw new Error("Импорт билдов доступен в окне Tauri.");
      const build = await parseBuild(String(fields.get("profile")), String(fields.get("export")), league, chosen,
        Number(fields.get("dps")), Number(fields.get("ehp")));
      if (ascendancy && build.ascendancy !== ascendancy) throw new Error("Восхождение в экспорте отличается от выбранного.");
      build.mainSkill = String(fields.get("mainSkill") ?? "").trim() || undefined;
      await saveNinjaBuild(league, build);
      setData(await getNinjaBuilds(league, chosen, ascendancy));
      setFeedback(`Билд ${build.name} сохранён на этом компьютере.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : String(reason));
    } finally {
      setBusy(false);
    }
  }

  return <>
    <label>Поиск умения
      <input type="search" value={skillQuery} onChange={event => setSkillQuery(event.target.value)} placeholder="Например, Comet" />
    </label>
    <label>Основное умение
      <select value={skillOption === "custom" || skill ? skillOption : ""} onChange={event => setSkillOption(event.target.value)}>
        <option value="">Все умения</option>
        {matchingSuggestions.length > 0 && <optgroup label="Для выбранных класса и лиги">
          {matchingSuggestions.map(item => <option key={item.name} value={skillKey(item.name)}>
          {item.name}{item.count > 0 ? ` · ${item.count} в подборке` : ""}
          </option>)}
        </optgroup>}
        {matchingCatalog.length > 0 && <optgroup label="Каталог активных умений PoE 2">
          {matchingCatalog.map(name => <option key={name} value={skillKey(name)}>{name}</option>)}
        </optgroup>}
        <option value="custom">Указать другое умение</option>
      </select>
    </label>
    {query && !matchingSuggestions.length && !matchingCatalog.length && <small>Умение не найдено по этому запросу.</small>}
    {skillOption === "custom" && <label>Название умения на английском
      <input value={customSkill} onChange={event => setCustomSkill(event.target.value)} maxLength={100} placeholder="Comet" />
    </label>}
    <a className="ported-primary ninja-search" href={buildSearch(league, chosen, averageDps, averageEhp, ascendancy, skill)}
      target="_blank" rel="noreferrer"
      title={ranked.length ? `Билдов в выборке ${ranked.length} · DPS ≥ ${averageDps.toLocaleString("ru-RU")} · EHP ≥ ${averageEhp.toLocaleString("ru-RU")}` : undefined}>
      <span>Открыть персонажей на poe.ninja</span><ExternalLink size={17} aria-hidden="true" />
    </a>
    <details>
      <summary>Добавить билд в подборку</summary>
      <p>Скопируй ссылку и код PoB из профиля персонажа 95+. Если в коде нет DPS или EHP, укажи их с профиля.</p>
      <form onSubmit={event => { event.preventDefault(); void submit(new FormData(event.currentTarget)); }}>
        <label>Ссылка на персонажа<input name="profile" required /></label>
        <label>Код Path of Building<textarea name="export" required /></label>
        <label>Основное умение из профиля · необязательно<input name="mainSkill" maxLength={100} placeholder="Comet" /></label>
        <label>DPS с профиля · необязательно<input type="number" name="dps" min="0" step="any" /></label>
        <label>EHP с профиля · необязательно<input type="number" name="ehp" min="0" step="any" /></label>
        <button disabled={busy}>Добавить билд</button>
      </form>
      {missing > 0 && <small>Добавленные билды без DPS или эффективного здоровья пока вне рейтинга · {missing}.</small>}
    </details>
    {error && <p role="alert">{error}</p>}
    {feedback && <p role="status">{feedback}</p>}
    {ranked.length > 0 ? <div className="ninja-table">
      <table>
        <thead><tr>{["Персонаж", "Подкласс", "Уровень", "DPS", "Эффективное здоровье", "Источник", "Профиль"]
          .map(title => <th key={title}>{title}</th>)}</tr></thead>
        <tbody>{ranked.map(build => <tr key={build.url}>
          <td>{build.name}</td><td>{build.ascendancy}</td><td>{build.level}</td>
          <td>{build.dps?.toLocaleString("ru-RU")}</td><td>{build.ehp?.toLocaleString("ru-RU")}</td>
          <td>{data?.local.some(entry => entry.url === build.url) ? "Добавлен вручную" : "Готовая подборка"}</td>
          <td><a href={build.url} target="_blank" rel="noreferrer">Открыть</a></td>
        </tr>)}</tbody>
      </table>
    </div> : data && <p className="ported-info">Для этого выбора пока нет эталонных билдов с обеими метриками.</p>}
  </>;
}
