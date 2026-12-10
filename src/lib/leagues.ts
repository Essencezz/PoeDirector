// Economy archives visible on poe.ninja. Its active-leagues API omits ended seasons.
export const pastTradeLeagues = ["Forbidden Rites", "Runes of Aldur", "HC Forbidden Rites", "HC Runes of Aldur"];
export const pastSoloLeagues = ["SSF Forbidden Rites", "SSF Runes of Aldur", "HC SSF Forbidden Rites", "HC SSF Runes of Aldur"];

export function isSoloLeague(name: string) {
  return /\bSSF\b/i.test(name);
}

export function leagueSlug(league: string) {
  const words = league.toLowerCase().replace(/[^a-z0-9 ]/g, "").split(/\s+/);
  const base = words.filter(word => !["hardcore", "hc", "ssf"].includes(word)).join("");
  const hardcore = words.includes("hardcore") || words.includes("hc");
  if (!base && hardcore && !words.includes("ssf")) return "hardcore";
  return base + (hardcore ? "hc" : "") + (words.includes("ssf") ? "ssf" : "");
}

export function ninjaEconomyUrl(league: string) {
  return `https://poe.ninja/ru/poe2/economy/${leagueSlug(league)}/currency`;
}
