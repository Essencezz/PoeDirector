import { invoke } from "@tauri-apps/api/core";
import { isTauriRuntime } from "./tauri";

export const categories = [
  ["Любой тип", ""], ["Кольцо", "accessory.ring"], ["Амулет", "accessory.amulet"],
  ["Пояс", "accessory.belt"], ["Сапоги", "armour.boots"], ["Перчатки", "armour.gloves"],
  ["Шлем", "armour.helmet"], ["Нательный доспех", "armour.chest"], ["Щит", "armour.shield"],
];

const key = (value: string) => value.toLowerCase().replace(/ё/g, "е").replace(/\s+/g, "");
const hasCyrillic = (value: string) => /[\u0400-\u04ff]/.test(value);
const statAliases = {
  "максимум здоровья": "pseudo.pseudo_total_life", "здоровье": "pseudo.pseudo_total_life",
  "к максимуму здоровья": "pseudo.pseudo_total_life", "хаосрез": "pseudo.pseudo_total_chaos_resistance",
  "сопротивление хаосу": "pseudo.pseudo_total_chaos_resistance",
  "сопротивление огню": "pseudo.pseudo_total_fire_resistance",
  "сопротивление холоду": "pseudo.pseudo_total_cold_resistance",
  "сопротивление молнии": "pseudo.pseudo_total_lightning_resistance",
  "скорость передвижения": "explicit.stat_2100679358", "скорость атаки": "explicit.stat_210067635",
  "скорость сотворения чар": "explicit.stat_2624005898",
};
const knownStats = new Map(Object.entries(statAliases).map(([name, id]) => [key(name), id]));
const baseAliases = {
  "золотое кольцо": "Gold Ring", "кольцо с рубином": "Ruby Ring",
  "кольцо с сапфиром": "Sapphire Ring", "кольцо с топазом": "Topaz Ring",
  "кольцо с аметистом": "Amethyst Ring", "кольцо с изумрудом": "Emerald Ring",
};
const knownBases = new Map(Object.entries(baseAliases).map(([name, base]) => [key(name), base]));
const identifier = /(?:^|\[)([a-z]+\.(?:stat_\d+|pseudo_[a-z0-9_]+))\]?$/i;
const number = "[+-]?[0-9]+(?:[.,][0-9]+)?";
const bounds = `(?<op>>=|<=|≥|≤|>|<)?\\s*(?<first>${number})\\s*%?(?:\\s*[-–—]\\s*(?<last>${number})\\s*%?)?\\+?`;
const prefix = new RegExp(`^${bounds}\\s*(?<name>\\p{L}.*)$`, "u");
const suffix = new RegExp(`^(?<name>\\p{L}.*?)\\s*${bounds}$`, "u");

interface Entry {
  id?: string;
  text?: string;
  type?: string;
  name?: string;
  flags?: { unique?: boolean };
}
interface Catalog { result: { entries: Entry[] }[] }
type Limits = { min?: number; max?: number };

function parseStat(line: string, index: number) {
  let [name, min, max, extra] = line.split("|").map(part => part.trim());
  let copied = false;
  if (min === undefined && !identifier.test(line) && !knownStats.has(key(line))) {
    const damage = line.match(new RegExp(`^(Добавляет\\s+от)\\s+(${number})\\s+до\\s+(${number})\\s+(урона.+)$`, "i"));
    if (damage) {
      const lower = Number(damage[2].replace(",", "."));
      const upper = Number(damage[3].replace(",", "."));
      if (lower > upper) throw new Error(`Строка ${index}: нижняя граница урона больше верхней.`);
      name = `${damage[1]} # до # ${damage[4]}`;
      min = String((lower + upper) / 2);
      copied = true;
    } else {
      const start = line.match(prefix);
      const match = start ?? line.match(suffix);
      if (match?.groups) {
        const { op, first, last } = match.groups;
        name = match.groups.name.trim();
        copied = !!start && !op && !last;
        if (["<", "<=", "≤"].includes(op)) max = first;
        else [min, max] = [first, last];
      }
    }
  }
  if (!/\p{L}/u.test(name) || extra !== undefined) {
    throw new Error(`Строка ${index}: укажи название свойства и при необходимости его границы.`);
  }
  const value: Limits = {};
  for (const [side, raw] of [["min", min], ["max", max]] as const) {
    if (!raw) continue;
    const normalized = raw.replace(/%$/, "").trim().replace(",", ".");
    if (!new RegExp(`^${number}$`).test(normalized) || !Number.isFinite(Number(normalized))) {
      throw new Error(`Строка ${index}: граница должна быть числом.`);
    }
    value[side] = Number(normalized);
  }
  if ((value.min ?? -Infinity) > (value.max ?? Infinity)) {
    throw new Error(`Строка ${index}: укажи допустимый диапазон.`);
  }
  return { name, value, copied, index };
}

const catalogs = new Map<string, { expires: number; request: Promise<Entry[]> }>();
const plainStat = (text: string) => text.replace(/[+-]?\s*#%?/g, "").trim().replace(/\s+/g, " ");

function catalog(russian: boolean, items: boolean): Promise<Entry[]> {
  if (!isTauriRuntime()) return Promise.resolve([]);
  const id = `${russian}:${items}`;
  const cached = catalogs.get(id);
  if (cached && cached.expires > Date.now()) return cached.request;
  const request = invoke<Catalog>("get_trade_catalog", { russian, items })
    .then(payload => payload.result.flatMap(group => group.entries))
    .catch(error => { catalogs.delete(id); throw error; });
  catalogs.set(id, { expires: Date.now() + 3600_000, request });
  return request;
}

export const tradeBaseLabels = [...Object.keys(baseAliases), ...Object.values(baseAliases)];
export const tradeStatLabels = Object.keys(statAliases).map(label => ({ label, insert: label, group: "" }));

export async function tradeSuggestions(russian: boolean, items: boolean) {
  const entries = await catalog(russian, items).catch(() => []);
  return entries.flatMap(entry => {
    if (items) {
      const label = entry.flags?.unique ? entry.name : !entry.name ? entry.text ?? entry.type : undefined;
      return label ? [{ label, insert: label, group: entry.flags?.unique ? "Уникальный предмет" : "" }] : [];
    }
    const label = entry.text && plainStat(entry.text);
    return label && entry.id ? [{ label, insert: `${label} [${entry.id}]`, group: entry.type ?? "" }] : [];
  });
}

export async function makeTradeUrl(league: string, category: string, baseInput: string, properties: string) {
  const base = baseInput.trim();
  let type = knownBases.get(key(base)) ?? base;
  let name: string | undefined;
  const findItem = (entries: Entry[], value: string, onlyUnique: boolean) => entries.find(entry => {
    if (entry.flags?.unique) return [entry.name, entry.text].some(label => label && key(label) === key(value));
    return !onlyUnique && !entry.name && [entry.text, entry.type].some(label => label && key(label) === key(value));
  });
  if (base && !knownBases.has(key(base))) {
    const items = await catalog(hasCyrillic(base), true).catch(() => []);
    const entry = findItem(items, base, false);
    if (entry?.type) type = entry.type;
    if (entry?.flags?.unique) name = entry.name;
  }
  const parsed: ReturnType<typeof parseStat>[] = [];
  for (const [index, raw] of properties.split(/\r?\n/).entries()) {
    const line = raw.trim();
    if (!line) continue;
    if (!identifier.test(line) && !knownStats.has(key(line)) && !line.includes("|") && !/\d/.test(line)) {
      const items = await catalog(hasCyrillic(line), true).catch(() => []);
      const unique = findItem(items, line, true);
      if (unique?.type && unique.name) {
        if (name && key(name) !== key(unique.name)) throw new Error("Для одного поиска выбери только один уникальный предмет.");
        if (type && key(type) !== key(unique.type)) throw new Error("Уникальный предмет не соответствует выбранной базе.");
        type = unique.type;
        name = unique.name;
        continue;
      }
    }
    parsed.push(parseStat(line, index + 1));
  }
  const used = new Set<string>();
  const filters = [];
  for (const stat of parsed) {
    const normalized = key(stat.name);
    let id = identifier.exec(stat.name)?.[1]?.toLowerCase() ?? knownStats.get(normalized);
    const same = parsed.filter(candidate => key(candidate.name) === normalized);
    const group = same.length === 2 && same.every(candidate => candidate.copied)
      ? same[0] === stat ? "implicit" : "explicit"
      : undefined;
    if (!id || group) {
      const entries = await catalog(hasCyrillic(stat.name), false).catch(() => {
        throw new Error(`Каталог PoE 2 Trade недоступен. Укажи ID свойства «${stat.name}».`);
      });
      const matching = entries.filter(entry => entry.id && entry.text &&
        [key(entry.text), key(entry.text.replace(/[+-]?\s*#%?/g, ""))].includes(normalized));
      const preferred = matching.filter(entry => entry.type === (group ?? "explicit"));
      const ids = new Set((group || preferred.length ? preferred : matching).map(entry => entry.id));
      if (ids.size !== 1) throw new Error(`Не удалось однозначно сопоставить «${stat.name}». Укажи точное название или ID.`);
      id = ids.values().next().value;
    }
    if (!id || used.has(id)) throw new Error(`Строка ${stat.index}: свойство уже указано выше.`);
    used.add(id);
    filters.push(Object.keys(stat.value).length ? { id, value: stat.value } : { id });
  }
  const query = {
    status: { option: "any" },
    stats: [{ type: "and", filters }],
    filters: { type_filters: { filters: {
      rarity: { option: name ? "unique" : "rare" },
      ...(category ? { category: { option: category } } : {}),
    } } },
    ...(type ? { type } : {}), ...(name ? { name } : {}),
  };
  return makeTradeSearchLink(league, query);
}

export async function makeTradeSearchLink(league: string, query: object, language: "ru" | "en" = "ru") {
  const compressed = new Blob([JSON.stringify(query)]).stream().pipeThrough(new CompressionStream("gzip"));
  const bytes = new Uint8Array(await new Response(compressed).arrayBuffer());
  const code = btoa(Array.from(bytes, byte => String.fromCharCode(byte)).join(""))
    .replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  const host = language === "ru" ? "ru.pathofexile.com" : "www.pathofexile.com";
  return `https://${host}/trade2/search/poe2/${encodeURIComponent(league)}/${code}`;
}
