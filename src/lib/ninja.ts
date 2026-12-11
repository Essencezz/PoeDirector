import { invoke } from "@tauri-apps/api/core";
import references from "../../ninja_reference_builds.json";
import { isTauriRuntime } from "./tauri";
import { leagueSlug } from "./leagues";

export const ninjaClasses = {
  Warrior: ["Воин", "Titan", "Warbringer", "Smith of Kitava"],
  Ranger: ["Следопыт", "Deadeye", "Pathfinder"],
  Witch: ["Ведьма", "Infernalist", "Blood Mage", "Lich", "Abyssal Lich"],
  Sorceress: ["Чародейка", "Stormweaver", "Chronomancer", "Disciple of Varashta"],
  Mercenary: ["Наёмник", "Witchhunter", "Gemling Legionnaire", "Tactician"],
  Monk: ["Монах", "Invoker", "Acolyte of Chayula", "Martial Artist"],
  Huntress: ["Охотница", "Amazon", "Ritualist", "Spirit Walker"],
  Druid: ["Друид", "Oracle", "Shaman"],
  Duelist: ["Дуэлянт", "Knight", "Master-at-Arms"],
  Shadow: ["Тень", "Assassin", "Infiltrator"],
} as const;

export type NinjaClass = keyof typeof ninjaClasses;
export type NinjaAscendancy = typeof ninjaClasses[NinjaClass] extends infer Class
  ? Class extends readonly [string, ...infer Ascendancies] ? Ascendancies[number] : never
  : never;
export interface NinjaBuild {
  url: string;
  name: string;
  character_class: NinjaClass;
  ascendancy: string;
  level: number;
  dps: number | null;
  ehp: number | null;
  equipment: Record<string, string>;
  mainSkill?: string;
}
interface ReferenceEntry { profile: string; export: string; dps?: number; ehp?: number; main_skill?: string }
interface Reference { reviewed_on?: string; builds: ReferenceEntry[]; main_skills?: Partial<Record<NinjaAscendancy, string[]>> }
type ReferenceCatalog = Record<string, Partial<Record<NinjaClass, Reference>>>;

const bundledCatalog: ReferenceCatalog = references;
const catalogUrl = "https://raw.githubusercontent.com/Essencezz/PoeDirector/main/ninja_reference_builds.json";
const catalogCache = "poedirector-reference-builds-v1";
let downloadedCatalog: ReferenceCatalog | undefined;

async function readCatalog(response: Response) {
  const raw = await response.text();
  if (raw.length > 12_000_000) throw new Error("Каталог билдов слишком большой.");
  const catalog: unknown = JSON.parse(raw);
  if (!catalog || typeof catalog !== "object" || Array.isArray(catalog)) throw new Error("Некорректный каталог билдов.");
  return catalog as ReferenceCatalog;
}

export async function refreshReferenceCatalog() {
  try {
    const response = await fetch(catalogUrl, { signal: AbortSignal.timeout(8000) });
    if (!response.ok) throw new Error("Каталог билдов недоступен.");
    downloadedCatalog = await readCatalog(response.clone());
    try { await (await caches.open(catalogCache)).put(catalogUrl, response); } catch { /* Offline cache is optional. */ }
    return true;
  } catch {
    if (downloadedCatalog) return false;
    try {
      const cached = await (await caches.open(catalogCache)).match(catalogUrl);
      if (!cached) return false;
      downloadedCatalog = await readCatalog(cached);
      return true;
    } catch { return false; }
  }
}

export function buildSearch(league: string, chosen: NinjaClass, dps: number, ehp: number, ascendancy?: NinjaAscendancy, skill?: string) {
  const classes = ascendancy ?? [chosen, ...ninjaClasses[chosen].slice(1)].join(",");
  const params = new URLSearchParams({ class: classes, "min-level": "95" });
  if (dps) params.set("min-dps", String(dps));
  if (ehp) params.set("min-ehp", String(ehp));
  if (skill) params.set("skills", skill);
  return `https://poe.ninja/poe2/builds/${leagueSlug(league)}?${params}`;
}

async function decodeExport(code: string) {
  const limit = 4_000_000;
  const trimmed = code.trim();
  if (trimmed.length > limit) throw new Error("Экспорт слишком большой.");
  let xml = trimmed;
  try {
    if (!trimmed.startsWith("<")) {
      const raw = atob(trimmed.replace(/\s+/g, "").replace(/-/g, "+").replace(/_/g, "/"));
      const reader = new Blob([Uint8Array.from(raw, char => char.charCodeAt(0))]).stream()
        .pipeThrough(new DecompressionStream("deflate")).getReader();
      const decoder = new TextDecoder("utf-8", { fatal: true });
      let size = 0;
      xml = "";
      try {
        while (true) {
          const chunk = await reader.read();
          if (chunk.done) break;
          size += chunk.value.byteLength;
          if (size > limit) throw new Error();
          xml += decoder.decode(chunk.value, { stream: true });
        }
        xml += decoder.decode();
      } finally {
        await reader.cancel().catch(() => {});
      }
    }
    if (new TextEncoder().encode(xml).length > limit || /<!\s*(?:DOCTYPE|ENTITY)\b/i.test(xml)) throw new Error();
  } catch {
    throw new Error("Вставь код экспорта PoB 2 или содержимое сохранённого XML.");
  }
  const document = new DOMParser().parseFromString(xml, "application/xml");
  if (document.querySelector("parsererror")) throw new Error("Вставь код экспорта PoB 2 или содержимое сохранённого XML.");
  if (document.documentElement.tagName !== "PathOfBuilding2") throw new Error("Нужен экспорт Path of Building для PoE 2.");
  return document.documentElement;
}

export async function parseBuild(profile: string, code: string, league: string, chosen: NinjaClass, dps = 0, ehp = 0): Promise<NinjaBuild> {
  let url: URL | undefined;
  try { url = new URL(profile.trim()); } catch { /* handled below */ }
  const match = url?.pathname.match(/^\/poe2\/builds\/([\w-]+)\/character\/([^/]+)\/([^/]+)\/?$/);
  if (!url || url.origin !== "https://poe.ninja" || url.username || url.password || !match) {
    throw new Error("Вставь ссылку на персонажа с poe.ninja.");
  }
  if (leagueSlug(match[1]) !== leagueSlug(league)) throw new Error("Лига ссылки отличается от выбранной в калькуляторе.");
  const root = await decodeExport(code);
  const build = root.querySelector(":scope > Build");
  const items = root.querySelector(":scope > Items");
  if (!build || !items) throw new Error("В экспорте отсутствуют данные персонажа или экипировка.");
  if (build.getAttribute("className") !== chosen) throw new Error("Класс в экспорте отличается от выбранного.");
  const rawLevel = build.getAttribute("level") ?? "";
  const level = Number(rawLevel);
  if (!/^\d+$/.test(rawLevel) || level < 95 || level > 100) throw new Error("Нужен персонаж уровня 95–100.");
  const stats = new Map(Array.from(build.querySelectorAll(":scope > PlayerStat"),
    stat => [stat.getAttribute("stat"), Number(stat.getAttribute("value"))]));
  const metric = (...names: string[]) => names.map(name => stats.get(name)).find(value => value && Number.isFinite(value) && value > 0);
  const activeSet = Array.from(items.querySelectorAll(":scope > ItemSet"))
    .find(set => set.getAttribute("id") === (items.getAttribute("activeItemSet") ?? "1")) ?? items;
  const swap = (activeSet.getAttribute("useSecondWeaponSet") ?? items.getAttribute("useSecondWeaponSet")) === "true";
  const entries = new Map(Array.from(items.querySelectorAll(":scope > Item"),
    item => [item.getAttribute("id"), item.textContent?.trim()]));
  const equipment: Record<string, string> = {};
  for (const slot of activeSet.querySelectorAll(":scope > Slot")) {
    const slotName = slot.getAttribute("name") ?? "";
    const text = entries.get(slot.getAttribute("itemId"));
    if (text && (!slotName.startsWith("Weapon ") || slotName.endsWith(" Swap") === swap)) {
      equipment[slotName.replace(/ Swap$/, "")] = text;
    }
  }
  if (!Object.keys(equipment).length) throw new Error("В активном наборе PoB нет экипировки.");
  return {
    url: url.origin + url.pathname.replace(/\/$/, ""), name: decodeURIComponent(match[3]),
    character_class: chosen, ascendancy: build.getAttribute("ascendClassName") ?? "", level,
    dps: metric("FullDPS", "CombinedDPS", "TotalDPS") ?? (dps || null),
    ehp: metric("TotalEHP") ?? (ehp || null), equipment,
  };
}

async function parseCandidates(reference: Reference | undefined, league: string, chosen: NinjaClass) {
  const entries = Array.isArray(reference?.builds) ? reference.builds : [];
  const settled = await Promise.allSettled(entries.map(async entry => ({
    ...await parseBuild(entry.profile, entry.export, league, chosen, entry.dps, entry.ehp),
    mainSkill: typeof entry.main_skill === "string" ? entry.main_skill.trim() : undefined,
  })));
  return [...new Map(settled.flatMap(result =>
    result.status === "fulfilled" && result.value.dps && result.value.ehp
      ? [[result.value.url, result.value] as const] : [])).values()];
}

function strongestVariants(candidates: NinjaBuild[]) {
  const variants = new Map<string, NinjaBuild[]>();
  for (const candidate of candidates) {
    if (!candidate.mainSkill) continue;
    const skill = candidate.mainSkill.toLowerCase();
    const group = variants.get(skill) ?? [];
    group.push(candidate);
    variants.set(skill, group);
  }
  const popular = [...variants.values()].sort((a, b) => b.length - a.length ||
    a[0].mainSkill!.localeCompare(b[0].mainSkill!))[0];
  if (!popular || popular.length < 2) return [...candidates]
    .sort((a, b) => b.dps! * b.ehp! - a.dps! * a.ehp! || b.level - a.level || a.name.localeCompare(b.name));

  const percentiles = (metric: "dps" | "ehp") => new Map(candidates.map(build => build[metric]!)
    .sort((a, b) => a - b).map((value, index) => [value, (index + 1) / candidates.length]));
  const dpsRanks = percentiles("dps"), ehpRanks = percentiles("ehp");
  const ranked = popular.map(build => {
    const dps = dpsRanks.get(build.dps!)!, ehp = ehpRanks.get(build.ehp!)!;
    return { build, balance: Math.min(dps, ehp), total: dps + ehp };
  }).sort((a, b) => b.balance - a.balance || b.total - a.total ||
    b.build.level - a.build.level || a.build.name.localeCompare(b.build.name));
  return ranked.slice(0, 5).map(entry => entry.build);
}

export function skillKey(skill: string | undefined) {
  return skill?.trim().toLowerCase() ?? "";
}

export function listMainSkills(builds: NinjaBuild[], suggestions: string[]) {
  const entries = new Map<string, { name: string; count: number }>();
  for (const name of suggestions) entries.set(skillKey(name), { name, count: 0 });
  const tagged = builds.filter(build => build.mainSkill?.trim());
  for (const { mainSkill } of new Map(tagged.map(build => [build.url, build])).values()) {
    if (!mainSkill) continue;
    const key = skillKey(mainSkill);
    const entry = entries.get(key) ?? { name: mainSkill.trim(), count: 0 };
    entry.count += 1;
    entries.set(key, entry);
  }
  return [...entries.values()].sort((a, b) => b.count - a.count);
}

export function chooseReferenceBuilds(builds: NinjaBuild[], skill?: string) {
  const skillFilter = skillKey(skill);
  const matching = skillFilter ? builds.filter(build => skillKey(build.mainSkill) === skillFilter) : builds;
  const scopes = new Set(matching.map(build => build.ascendancy));
  return [...scopes].flatMap(scope => {
    const selected = strongestVariants(matching.filter(build => build.ascendancy === scope));
    return skillFilter ? selected.slice(0, 5) : selected;
  });
}

export async function getNinjaBuilds(league: string, chosen: NinjaClass, ascendancy?: NinjaAscendancy) {
  const slug = leagueSlug(league);
  const bundled = bundledCatalog[slug]?.[chosen];
  const online = downloadedCatalog?.[slug]?.[chosen];
  const useOnline = online && (!bundled || (online.reviewed_on ?? "") >= (bundled.reviewed_on ?? ""));
  const [preset, local] = await Promise.all([
    (async () => {
      if (useOnline) {
        const fresh = await parseCandidates(online, league, chosen);
        if (fresh.length) return fresh;
      }
      return parseCandidates(bundled, league, chosen);
    })(),
    isTauriRuntime() ? invoke<NinjaBuild[]>("list_craft_builds", { league, class: chosen }) : Promise.resolve([]),
  ]);
  const inScope = (build: NinjaBuild) => !ascendancy || build.ascendancy === ascendancy;
  const skillLists = { ...bundled?.main_skills, ...(useOnline ? online.main_skills : undefined) };
  const lists = ascendancy ? [skillLists[ascendancy]] : Object.values(skillLists);
  const suggestions = lists.flatMap(list => Array.isArray(list)
    ? list.filter((name): name is string => typeof name === "string" && name.trim() !== "").map(name => name.trim()) : []);
  return { preset: preset.filter(inScope), local: local.filter(inScope), suggestions };
}

export function saveNinjaBuild(league: string, build: NinjaBuild) {
  return invoke<void>("save_craft_build", { league, build });
}
