import { makeTradeSearchLink } from "./trade";

type TradeBase = readonly [russian: string, english: string];
type BookmarkCategory = {
  id: string;
  name: string;
  sockets: boolean;
  bases: readonly TradeBase[];
};

export const bookmarkCategories: readonly BookmarkCategory[] = [
  { id: "accessory.ring", name: "Кольца", sockets: false, bases: [
    ["Золотое кольцо", "Gold Ring"], ["Радужное кольцо", "Prismatic Ring"],
    ["Кольцо без камня", "Unset Ring"], ["Кольцо с аметистом", "Amethyst Ring"],
    ["Кольцо с рубином", "Ruby Ring"], ["Кольцо с сапфиром", "Sapphire Ring"],
  ] },
  { id: "accessory.amulet", name: "Амулеты", sockets: false, bases: [
    ["Звёздный амулет", "Stellar Amulet"], ["Золотой амулет", "Gold Amulet"],
    ["Амулет с нефритом", "Jade Amulet"], ["Амулет с лазуритом", "Lapis Amulet"],
  ] },
  { id: "accessory.belt", name: "Пояса", sockets: false, bases: [
    ["Практичный ремень", "Utility Belt"], ["Широкий ремень", "Wide Belt"], ["Тяжёлый ремень", "Heavy Belt"],
  ] },
  { id: "armour.chest", name: "Нагрудники", sockets: true, bases: [
    ["Кираса вождя", "Warlord Cuirass"], ["Нечестивое облачение", "Vile Robe"],
    ["Струящееся одеяние", "Flowing Raiment"], ["Оперённое одеяние", "Feathered Raiment"],
  ] },
  { id: "armour.helmet", name: "Шлемы", sockets: true, bases: [
    ["Фамильная тиара", "Ancestral Tiara"], ["Тиара Камасы", "Kamasan Tiara"],
  ] },
  { id: "armour.gloves", name: "Перчатки", sockets: true, bases: [
    ["Перчатки из чешуи сирены", "Sirenscale Gloves"], ["Перчатки ваал", "Vaal Gloves"], ["Богатые перчатки", "Opulent Gloves"],
  ] },
  { id: "armour.boots", name: "Сапоги", sockets: true, bases: [
    ["Сандалии Сехемы", "Sekhema Sandals"], ["Сандалии хранителя песков", "Sandsworn Sandals"], ["Сапоги из кожи рептилии", "Drakeskin Boots"],
  ] },
  { id: "armour.shield", name: "Щиты", sockets: false, bases: [] },
  { id: "armour.focus", name: "Фокусы", sockets: false, bases: [["Фокус Тасалио", "Tasalian Focus"]] },
  { id: "weapon.bow", name: "Луки", sockets: true, bases: [["Двойной лук", "Gemini Bow"], ["Лук изничтожителя", "Obliterator Bow"]] },
  { id: "weapon.crossbow", name: "Арбалеты", sockets: true, bases: [["Осадный самострел", "Siege Crossbow"]] },
  { id: "weapon.spear", name: "Копья", sockets: true, bases: [["Копьё Акойи", "Akoyan Spear"], ["Величественное копьё", "Grand Spear"]] },
  { id: "weapon.warstaff", name: "Боевые посохи", sockets: true, bases: [["Зловещий боевой посох", "Sinister Quarterstaff"]] },
  { id: "weapon.staff", name: "Посохи", sockets: true, bases: [["Ревущий посох", "Roaring Staff"]] },
  { id: "weapon.wand", name: "Жезлы", sockets: true, bases: [["Дуэльный жезл", "Dueling Wand"], ["Переливающий жезл", "Siphoning Wand"]] },
  { id: "weapon.sceptre", name: "Скипетры", sockets: false, bases: [["Гремящий скипетр", "Rattling Sceptre"], ["Скипетр стоика", "Stoic Sceptre"]] },
  { id: "weapon.twomace", name: "Двуручные булавы", sockets: true, bases: [["Массивный молот", "Massive Greathammer"], ["Дубина Тахоа", "Tawhoan Greatclub"]] },
  { id: "weapon.talisman", name: "Талисманы", sockets: false, bases: [["Талисман Маджи", "Maji Talisman"]] },
];

export const bookmarkModes = [
  { id: "normal", label: "Обычные базы" },
  { id: "socketed", label: "Обычные с 2+ гнёздами" },
  { id: "magic", label: "Волшебные базы" },
] as const;
export type BookmarkMode = typeof bookmarkModes[number]["id"];

export function bookmarkTradeLink(league: string, category: string, mode: BookmarkMode, level: number, language: "ru" | "en", base?: TradeBase) {
  return makeTradeSearchLink(league, {
    status: { option: "securable" },
    stats: [{ type: "and", filters: [] }],
    ...(base ? { type: base[language === "ru" ? 0 : 1] } : {}),
    filters: {
      type_filters: { filters: {
        category: { option: category },
        rarity: { option: mode === "magic" ? "magic" : "normal" },
        ilvl: { min: level },
      } },
      misc_filters: { filters: { corrupted: { option: "false" } } },
      ...(mode === "socketed" ? { equipment_filters: { filters: { rune_sockets: { min: 2 } } } } : {}),
    },
  }, language);
}
