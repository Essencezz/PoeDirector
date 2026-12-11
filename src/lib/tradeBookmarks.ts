import { makeTradeSearchLink } from "./trade";

type TradeBase = readonly [russian: string, english: string, iconPath: string, description: string];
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
    ["Золотое кольцо", "Gold Ring", "Rings/Basetypes/GoldRing", "6–15% повышение редкости найденных предметов"],
    ["Радужное кольцо", "Prismatic Ring", "Rings/Basetypes/PrismaticRing", "+7–10% ко всем сопротивлениям стихиям"],
    ["Кольцо без камня", "Unset Ring", "Rings/Basetypes/UnsetRing", "Даёт 1 дополнительную ячейку умения"],
    ["Кольцо с аметистом", "Amethyst Ring", "Rings/Basetypes/AmethystRing", "+7–13% к сопротивлению хаосу"],
    ["Кольцо с рубином", "Ruby Ring", "Rings/Basetypes/RubyRing", "+20–30% к сопротивлению огню"],
    ["Кольцо с сапфиром", "Sapphire Ring", "Rings/Basetypes/SapphireRing", "+20–30% к сопротивлению холоду"],
  ] },
  { id: "accessory.amulet", name: "Амулеты", sockets: false, bases: [
    ["Звёздный амулет", "Stellar Amulet", "Amulets/Basetypes/StellarAmulet", "+5–7 ко всем характеристикам"],
    ["Золотой амулет", "Gold Amulet", "Amulets/Basetypes/GoldAmulet", "12–20% повышение редкости найденных предметов"],
    ["Амулет с нефритом", "Jade Amulet", "Amulets/Basetypes/JadeAmulet", "+10–15 к ловкости"],
    ["Амулет с лазуритом", "Lapis Amulet", "Amulets/Basetypes/LapisAmulet", "+10–15 к интеллекту"],
  ] },
  { id: "accessory.belt", name: "Пояса", sockets: false, bases: [
    ["Практичный ремень", "Utility Belt", "Belts/Basetypes/Belt10", "20% восстановления от флаконов применяется мгновенно"],
    ["Широкий ремень", "Wide Belt", "Belts/Basetypes/Belt03", "На 20–30% больше получаемых зарядов флаконов"],
    ["Тяжёлый ремень", "Heavy Belt", "Belts/Basetypes/Belt09", "На 20–30% выше порог оглушения"],
  ] },
  { id: "armour.chest", name: "Нагрудники", sockets: true, bases: [
    ["Кираса вождя", "Warlord Cuirass", "Armours/BodyArmours/Basetypes/BodyStr10", "Броня · 15–25% брони действует и против урона от стихий"],
    ["Нечестивое облачение", "Vile Robe", "Armours/BodyArmours/Basetypes/BodyInt03", "Энергетический щит · 171 базового ЭЩ"],
    ["Струящееся одеяние", "Flowing Raiment", "Armours/BodyArmours/Basetypes/BodyInt06", "Энергетический щит · на 40–50% быстрее регенерирует мана"],
    ["Оперённое одеяние", "Feathered Raiment", "Armours/BodyArmours/Basetypes/BodyInt10", "Энергетический щит · 5–10% урона снимает ману прежде здоровья"],
  ] },
  { id: "armour.helmet", name: "Шлемы", sockets: true, bases: [
    ["Фамильная тиара", "Ancestral Tiara", "Armours/Helmets/Basetypes/HelmetInt08", "Энергетический щит · 109 базового ЭЩ"],
    ["Тиара Камасы", "Kamasan Tiara", "Armours/Helmets/Basetypes/HelmetInt05", "Энергетический щит · 103 базового ЭЩ"],
  ] },
  { id: "armour.gloves", name: "Перчатки", sockets: true, bases: [
    ["Перчатки из чешуи сирены", "Sirenscale Gloves", "Armours/Gloves/Basetypes/GlovesInt06", "Энергетический щит · 54 базового ЭЩ"],
    ["Перчатки ваал", "Vaal Gloves", "Armours/Gloves/Basetypes/GlovesInt05", "Энергетический щит · 51 базового ЭЩ"],
    ["Богатые перчатки", "Opulent Gloves", "Armours/Gloves/Basetypes/GlovesInt04", "Энергетический щит · 48 базового ЭЩ"],
  ] },
  { id: "armour.boots", name: "Сапоги", sockets: true, bases: [
    ["Сандалии Сехемы", "Sekhema Sandals", "Armours/Boots/Basetypes/BootsInt06", "Энергетический щит · 83 базового ЭЩ"],
    ["Сандалии хранителя песков", "Sandsworn Sandals", "Armours/Boots/Basetypes/BootsInt05", "Энергетический щит · 78 базового ЭЩ"],
    ["Сапоги из кожи рептилии", "Drakeskin Boots", "Armours/Boots/Basetypes/BootsDex06", "Уклонение · 255 базового уклонения"],
  ] },
  { id: "armour.shield", name: "Щиты", sockets: false, bases: [], iconPath: "Offhand/Shields/Tower08" },
  { id: "armour.focus", name: "Фокусы", sockets: false, bases: [["Фокус Тасалио", "Tasalian Focus", "Offhand/Foci/Basetypes/Focus10", "Фокус на энергетический щит · 91 базового ЭЩ"]] },
  { id: "weapon.bow", name: "Луки", sockets: true, bases: [["Двойной лук", "Gemini Bow", "Weapons/TwoHandWeapons/Bows/Basetypes/Bow06", "+50% к превосходящему шансу выпустить дополнительную стрелу"],
    ["Лук изничтожителя", "Obliterator Bow", "Weapons/TwoHandWeapons/Bows/Basetypes/Bow09", "62–115 физического урона · на 50% меньше дальность снарядов"]] },
  { id: "weapon.crossbow", name: "Арбалеты", sockets: true, bases: [["Осадный самострел", "Siege Crossbow", "Weapons/TwoHandWeapons/Crossbows/2HCrossbow07", "Умения гранат выпускают дополнительный снаряд"]] },
  { id: "weapon.spear", name: "Копья", sockets: true, bases: [["Копьё Акойи", "Akoyan Spear", "Weapons/OneHandWeapons/OneHandSpears/1HSpear10", "7% базового шанса критического удара · даёт «Бросок копья»"],
    ["Величественное копьё", "Grand Spear", "Weapons/OneHandWeapons/OneHandSpears/1HSpear08", "На 25% больше дальность ударов этим оружием"]] },
  { id: "weapon.warstaff", name: "Боевые посохи", sockets: true, bases: [["Зловещий боевой посох", "Sinister Quarterstaff", "Weapons/TwoHandWeapons/WarStaves/Warstaff03", "12% базового шанса критического удара"]] },
  { id: "weapon.staff", name: "Посохи", sockets: true, bases: [["Ревущий посох", "Roaring Staff", "Weapons/TwoHandWeapons/Staves/Basetypes/Staff10", "Даёт умение «Высвобождение»"]] },
  { id: "weapon.wand", name: "Жезлы", sockets: true, bases: [["Дуэльный жезл", "Dueling Wand", "Weapons/OneHandWeapons/Wands/Basetypes/Wand13", "Даёт умение «Чароплёт»"],
    ["Переливающий жезл", "Siphoning Wand", "Weapons/OneHandWeapons/Wands/Basetypes/Wand04", "Даёт умение «Перелив энергии»"]] },
  { id: "weapon.sceptre", name: "Скипетры", sockets: false, bases: [["Гремящий скипетр", "Rattling Sceptre", "Weapons/OneHandWeapons/Scepters/Basetypes/Sceptre01", "Даёт умение призыва скелетов-воинов"],
    ["Скипетр стоика", "Stoic Sceptre", "Weapons/OneHandWeapons/Scepters/Basetypes/Sceptre02", "Даёт умение «Дисциплина»"]] },
  { id: "weapon.twomace", name: "Двуручные булавы", sockets: true, bases: [["Массивный молот", "Massive Greathammer", "Weapons/TwoHandWeapons/TwoHandMaces/Basetypes/2HMace07", "119–161 базового физического урона"],
    ["Дубина Тахоа", "Tawhoan Greatclub", "Weapons/TwoHandWeapons/TwoHandMaces/Basetypes/2HMace10", "Боевые кличи усиливают ещё одну атаку"]] },
  { id: "weapon.talisman", name: "Талисманы", sockets: false, bases: [["Талисман Маджи", "Maji Talisman", "Offhand/Talismans/RabidTalisman", "+7–10 к максимуму ярости"]] },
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
