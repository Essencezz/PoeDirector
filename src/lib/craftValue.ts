import type { CraftAction, CraftItem, CraftPool } from "./tauri";
import type { NinjaBuild } from "./ninja";

const fixedSlots: Record<string, string[]> = {
  Ring: ["Ring 1", "Ring 2", "Ring 3"], Amulet: ["Amulet"], "Body Armour": ["Body Armour"],
  Helmet: ["Helmet"], Gloves: ["Gloves"], Boots: ["Boots"], Belt: ["Belt"],
};
const modKey = (value: string) => value.toLowerCase().replace(/ё/g, "е").replace(/[^\p{L}]/gu, "");

export function buildTargets(builds: NinjaBuild[], item: CraftItem, pool: CraftPool) {
  return builds.flatMap(build => Object.entries(build.equipment).flatMap(([slot, raw]) => {
    const lines = raw.split(/\r?\n/);
    const fixed = fixedSlots[item.item_class];
    if (fixed ? !fixed.includes(slot) : lines[2]?.trim().toLowerCase() !== item.name.toLowerCase()) return [];
    if (lines[0]?.trim().toLowerCase() !== "rarity: rare") return [];
    const start = lines.findIndex(line => /^Implicits:\s*\d+$/i.test(line.trim()));
    if (start < 0) return [];
    const implicitCount = Number(lines[start].split(":")[1]);
    const affixes = lines.slice(start + 1 + implicitCount).filter(line => line.trim())
      .map(line => line.trim().replace(/^(?:\{[^}]*\})+/, ""));
    const lookup = (line: string) => pool.modifiers.filter(modifier =>
      [modifier.name, modifier.id.split("|")[1]].some(label => modKey(label) === modKey(line)));
    const targets = new Set<string>();
    for (let i = 0; i < affixes.length; i++) {
      const pair = i + 1 < affixes.length ? lookup(`${affixes[i]}, ${affixes[i + 1]}`) : [];
      const matches = pair.length === 1 ? pair : lookup(affixes[i]);
      if (matches.length === 1) targets.add(matches[0].id);
      if (pair.length === 1) i++;
    }
    return targets.size ? [{ id: `${build.url}:${slot}`, build, slot, targets }] : [];
  }));
}

export function chance(action: CraftAction, targets: Set<string> | null, tierOnly: boolean) {
  if (action.outcomes.some(entry => entry.weight === null)) return null;
  const total = action.outcomes.reduce((sum, entry) => sum + (entry.weight ?? 0), 0);
  if (!total) return 0;
  const target = action.outcomes.reduce((sum, entry) => {
    if (targets && !targets.has(entry.id)) return sum;
    return sum + (tierOnly ? entry.tiers.reduce((subtotal, [tier, weight]) =>
      subtotal + (tier === 1 ? weight ?? 0 : 0), 0) : entry.weight ?? 0);
  }, 0);
  return target / total;
}

const currencyIds: Record<string, string> = {
  "Сфера превращения": "CurrencyUpgradeToMagic", "Сфера усиления": "CurrencyAddModToMagic",
  "Сфера царей": "CurrencyUpgradeMagicToRare", "Сфера возвышения": "CurrencyAddModToRare",
  "Большая сфера возвышения": "CurrencyAddModToRare2", "Совершенная сфера возвышения": "CurrencyAddModToRare3",
  "Omen of Sinistral Exaltation": "OmenOnExaltAddPrefixes", "Omen of Dextral Exaltation": "OmenOnExaltAddSuffixes",
};
export function actionCost(name: string, prices: Record<string, number>) {
  const values = name.split(" + ").map(part => prices[`Metadata/Items/Currency/${currencyIds[part]}`]);
  return values.every(value => value !== undefined) ? values.reduce((sum, value) => sum + value, 0) : undefined;
}
