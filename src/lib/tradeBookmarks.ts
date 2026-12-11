import { makeTradeSearchLink } from "./trade";

type TradeBase = readonly [russian: string, english: string, iconPath: string];
type BookmarkCategory = {
  id: string;
  name: string;
  sockets: boolean;
} & (
  | { bases: readonly [TradeBase, ...TradeBase[]] }
  | { bases: readonly []; iconPath: string }
);

export const bookmarkCategories: readonly BookmarkCategory[] = [
  { id: "accessory.ring", name: "Кольца", sockets: false, bases: [
    ["Золотое кольцо", "Gold Ring", "Rings/Basetypes/GoldRing"],
    ["Радужное кольцо", "Prismatic Ring", "Rings/Basetypes/PrismaticRing"],
    ["Кольцо без камня", "Unset Ring", "Rings/Basetypes/UnsetRing"],
    ["Кольцо с аметистом", "Amethyst Ring", "Rings/Basetypes/AmethystRing"],
    ["Кольцо с рубином", "Ruby Ring", "Rings/Basetypes/RubyRing"],
    ["Кольцо с сапфиром", "Sapphire Ring", "Rings/Basetypes/SapphireRing"],
  ] },
  { id: "accessory.amulet", name: "Амулеты", sockets: false, bases: [
    ["Звёздный амулет", "Stellar Amulet", "Amulets/Basetypes/StellarAmulet"],
    ["Золотой амулет", "Gold Amulet", "Amulets/Basetypes/GoldAmulet"],
    ["Амулет с нефритом", "Jade Amulet", "Amulets/Basetypes/JadeAmulet"],
    ["Амулет с лазуритом", "Lapis Amulet", "Amulets/Basetypes/LapisAmulet"],
  ] },
  { id: "accessory.belt", name: "Пояса", sockets: false, bases: [
    ["Практичный ремень", "Utility Belt", "Belts/Basetypes/Belt10"],
    ["Широкий ремень", "Wide Belt", "Belts/Basetypes/Belt03"],
    ["Тяжёлый ремень", "Heavy Belt", "Belts/Basetypes/Belt09"],
  ] },
  { id: "armour.chest", name: "Нагрудники", sockets: true, bases: [
    ["Кираса вождя", "Warlord Cuirass", "Armours/BodyArmours/Basetypes/BodyStr10"],
    ["Нечестивое облачение", "Vile Robe", "Armours/BodyArmours/Basetypes/BodyInt03"],
    ["Струящееся одеяние", "Flowing Raiment", "Armours/BodyArmours/Basetypes/BodyInt06"],
    ["Оперённое одеяние", "Feathered Raiment", "Armours/BodyArmours/Basetypes/BodyInt10"],
  ] },
  { id: "armour.helmet", name: "Шлемы", sockets: true, bases: [
    ["Фамильная тиара", "Ancestral Tiara", "Armours/Helmets/Basetypes/HelmetInt08"],
    ["Тиара Камасы", "Kamasan Tiara", "Armours/Helmets/Basetypes/HelmetInt05"],
  ] },
  { id: "armour.gloves", name: "Перчатки", sockets: true, bases: [
    ["Перчатки из чешуи сирены", "Sirenscale Gloves", "Armours/Gloves/Basetypes/GlovesInt06"],
    ["Перчатки ваал", "Vaal Gloves", "Armours/Gloves/Basetypes/GlovesInt05"],
    ["Богатые перчатки", "Opulent Gloves", "Armours/Gloves/Basetypes/GlovesInt04"],
  ] },
  { id: "armour.boots", name: "Сапоги", sockets: true, bases: [
    ["Сандалии Сехемы", "Sekhema Sandals", "Armours/Boots/Basetypes/BootsInt06"],
    ["Сандалии хранителя песков", "Sandsworn Sandals", "Armours/Boots/Basetypes/BootsInt05"],
    ["Сапоги из кожи рептилии", "Drakeskin Boots", "Armours/Boots/Basetypes/BootsDex06"],
  ] },
  { id: "armour.shield", name: "Щиты", sockets: false, bases: [], iconPath: "Offhand/Shields/Tower08" },
  { id: "armour.focus", name: "Фокусы", sockets: false, bases: [["Фокус Тасалио", "Tasalian Focus", "Offhand/Foci/Basetypes/Focus10"]] },
  { id: "weapon.bow", name: "Луки", sockets: true, bases: [["Двойной лук", "Gemini Bow", "Weapons/TwoHandWeapons/Bows/Basetypes/Bow06"],
    ["Лук изничтожителя", "Obliterator Bow", "Weapons/TwoHandWeapons/Bows/Basetypes/Bow09"]] },
  { id: "weapon.crossbow", name: "Арбалеты", sockets: true, bases: [["Осадный самострел", "Siege Crossbow", "Weapons/TwoHandWeapons/Crossbows/2HCrossbow07"]] },
  { id: "weapon.spear", name: "Копья", sockets: true, bases: [["Копьё Акойи", "Akoyan Spear", "Weapons/OneHandWeapons/OneHandSpears/1HSpear10"],
    ["Величественное копьё", "Grand Spear", "Weapons/OneHandWeapons/OneHandSpears/1HSpear08"]] },
  { id: "weapon.warstaff", name: "Боевые посохи", sockets: true, bases: [["Зловещий боевой посох", "Sinister Quarterstaff", "Weapons/TwoHandWeapons/WarStaves/Warstaff03"]] },
  { id: "weapon.staff", name: "Посохи", sockets: true, bases: [["Ревущий посох", "Roaring Staff", "Weapons/TwoHandWeapons/Staves/Basetypes/Staff10"]] },
  { id: "weapon.wand", name: "Жезлы", sockets: true, bases: [["Дуэльный жезл", "Dueling Wand", "Weapons/OneHandWeapons/Wands/Basetypes/Wand13"],
    ["Переливающий жезл", "Siphoning Wand", "Weapons/OneHandWeapons/Wands/Basetypes/Wand04"]] },
  { id: "weapon.sceptre", name: "Скипетры", sockets: false, bases: [["Гремящий скипетр", "Rattling Sceptre", "Weapons/OneHandWeapons/Scepters/Basetypes/Sceptre01"],
    ["Скипетр стоика", "Stoic Sceptre", "Weapons/OneHandWeapons/Scepters/Basetypes/Sceptre02"]] },
  { id: "weapon.twomace", name: "Двуручные булавы", sockets: true, bases: [["Массивный молот", "Massive Greathammer", "Weapons/TwoHandWeapons/TwoHandMaces/Basetypes/2HMace07"],
    ["Дубина Тахоа", "Tawhoan Greatclub", "Weapons/TwoHandWeapons/TwoHandMaces/Basetypes/2HMace10"]] },
  { id: "weapon.talisman", name: "Талисманы", sockets: false, bases: [["Талисман Маджи", "Maji Talisman", "Offhand/Talismans/RabidTalisman"]] },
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
