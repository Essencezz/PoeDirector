import { invoke } from "@tauri-apps/api/core";
import references from "../../ninja_reference_builds.json";
import { isTauriRuntime } from "./tauri";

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
}
interface Reference { reviewed_on: string; builds: { profile: string; export: string; dps?: number; ehp?: number }[] }

export function leagueSlug(league: string) {
  const words = league.toLowerCase().replace(/[^a-z0-9 ]/g, "").split(/\s+/);
  return words.filter(word => !["hardcore", "hc", "ssf"].includes(word)).join("") +
    (words.some(word => word === "hardcore" || word === "hc") ? "hc" : "") +
    (words.includes("ssf") ? "ssf" : "");
}

export function buildSearch(league: string, chosen: NinjaClass, dps: number, ehp: number, ascendancy?: NinjaAscendancy) {
  const classes = ascendancy ?? [chosen, ...ninjaClasses[chosen].slice(1)].join(",");
  const params = new URLSearchParams({ class: classes, "min-level": "95" });
  if (dps) params.set("min-dps", String(dps));
  if (ehp) params.set("min-ehp", String(ehp));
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

export async function getNinjaBuilds(league: string, chosen: NinjaClass) {
  const reference = (references as Record<string, Partial<Record<NinjaClass, Reference>>>)[leagueSlug(league)]?.[chosen];
  const [preset, local] = await Promise.all([
    Promise.all((reference?.builds ?? []).map(entry => parseBuild(entry.profile, entry.export, league, chosen, entry.dps, entry.ehp))),
    isTauriRuntime() ? invoke<NinjaBuild[]>("list_craft_builds", { league, class: chosen }) : Promise.resolve([]),
  ]);
  return { preset, local, reviewed: reference?.reviewed_on };
}

export function saveNinjaBuild(league: string, build: NinjaBuild) {
  return invoke<void>("save_craft_build", { league, build });
}
