use serde::Serialize;

#[derive(Serialize)]
pub struct ItemSummary {
    pub name: String,
    pub rarity: &'static str,
    pub level: Option<u32>,
    pub tier: Option<u32>,
    pub blocked: bool,
    pub item_class: String,
    pub affixes: Vec<String>,
    defences: String,
}

pub fn parse_item_summary(text: &str) -> Result<ItemSummary, &'static str> {
    let mut blocks = Vec::new();
    let mut block = Vec::new();
    for line in text.lines().map(str::trim).filter(|line| !line.is_empty()) {
        if line.len() >= 4 && line.bytes().all(|byte| byte == b'-') {
            blocks.push(std::mem::take(&mut block));
        } else {
            block.push(line);
        }
    }
    blocks.push(block);
    let field = |keys: &[&str]| {
        blocks.iter().flatten().find_map(|line| {
            let (key, value) = line.split_once(':')?;
            keys.contains(&key.trim().to_lowercase().as_str())
                .then_some(value.trim())
        })
    };
    let mut header = None;
    for block in &blocks {
        if let Some((index, rarity)) = block.iter().enumerate().find_map(|(i, line)| {
            let (key, value) = line.split_once(':')?;
            matches!(key.trim().to_lowercase().as_str(), "rarity" | "редкость")
                .then_some((i, value.trim()))
        }) {
            header = Some((
                rarity,
                block
                    .get(index + 1..)
                    .and_then(|tail| tail.last())
                    .copied()
                    .unwrap_or("Предмет"),
            ));
            break;
        }
    }
    let (rarity, name) = header.ok_or(
        "Скопируй предмет целиком через Ctrl+C в игре, включая редкость и уровень предмета.",
    )?;
    let rarity = match rarity.to_lowercase().as_str() {
        "normal" | "обычный" => "Обычный",
        "magic" | "волшебный" => "Волшебный",
        "rare" | "редкий" => "Редкий",
        "unique" | "уникальный" => "Уникальный",
        _ => return Err("В этой категории нет обычных префиксов и суффиксов для расчёта сфер."),
    };
    let blocked = rarity == "Уникальный"
        || blocks.iter().flatten().any(|line| {
            matches!(
                line.to_lowercase().replace('ё', "е").as_str(),
                "corrupted"
                    | "mirrored"
                    | "unidentified"
                    | "осквернено"
                    | "осквернен"
                    | "осквернена"
                    | "отражено"
                    | "неопознано"
                    | "не опознано"
            )
        });
    let level = field(&["item level", "уровень предмета"])
        .map(|value| {
            value
                .parse::<u32>()
                .ok()
                .filter(|&level| level > 0)
                .ok_or("Уровень предмета должен быть положительным.")
        })
        .transpose()?;
    let class = field(&["item class", "класс предметов", "класс предмета"])
        .unwrap_or_default()
        .to_lowercase();
    let class = aliases().classes.get(&class).cloned().unwrap_or(class);
    let atlas = matches!(class.as_str(), "Waystone" | "Tablet");
    if level.is_none() && rarity != "Уникальный" && !atlas {
        return Err("В скопированном тексте нет уровня предмета.");
    }
    let tier = field(&[
        "waystone tier",
        "map tier",
        "тир путевого камня",
        "тир путеводного камня",
        "тир карты",
    ])
    .and_then(|value| value.parse().ok());
    if class == "Waystone" && tier.is_none() && rarity != "Уникальный" {
        return Err("В скопированном тексте нет тира путевого камня.");
    }
    let lines: Vec<_> = blocks.iter().flatten().copied().collect();
    let level_index = lines.iter().position(|line| {
        line.split_once(':').is_some_and(|(key, _)| {
            matches!(
                key.trim().to_lowercase().as_str(),
                "item level" | "уровень предмета"
            )
        })
    });
    let defence = |labels: &[&str]| {
        lines[..level_index.unwrap_or(lines.len())]
            .iter()
            .any(|line| {
                line.split_once(':')
                    .is_some_and(|(key, _)| labels.contains(&key.trim().to_lowercase().as_str()))
            })
    };
    let defences = if matches!(
        class.as_str(),
        "Body Armour" | "Helmet" | "Gloves" | "Boots" | "Shield"
    ) {
        [
            ("STR", defence(&["armour", "броня"])),
            ("DEX", defence(&["evasion rating", "уклонение"])),
            ("INT", defence(&["energy shield", "энергетический щит"])),
        ]
        .into_iter()
        .filter_map(|(tag, present)| present.then_some(tag))
        .collect::<Vec<_>>()
        .join("/")
    } else {
        String::new()
    };
    let first_affix =
        level_index.map_or_else(|| blocks.first().map_or(0, Vec::len), |index| index + 1);
    let affixes = if rarity == "Обычный" || blocked {
        Vec::new()
    } else {
        lines[first_affix..]
            .iter()
            .filter_map(|line| {
                let lower = line.to_lowercase();
                let metadata = [
                    "quality",
                    "качество",
                    "waystone tier",
                    "map tier",
                    "тир ",
                    "item quantity",
                    "item rarity",
                    "monster ",
                    "pack size",
                    "uses remaining",
                    "количество предметов",
                    "редкость предметов",
                    "размер групп",
                ];
                let markers = [
                    "(implicit",
                    "(enchant",
                    "(rune",
                    "(socketed",
                    "(собственное",
                    "(чары",
                    "(руна",
                ];
                if line.starts_with(['{', '['])
                    || metadata.iter().any(|key| lower.starts_with(key))
                    || markers.iter().any(|marker| lower.contains(marker))
                {
                    return None;
                }
                let clean = line
                    .rsplit_once(" (")
                    .filter(|(_, marker)| {
                        [
                            "fractured)",
                            "desecrated)",
                            "расколотое)",
                            "осквернённое свойство)",
                            "оскверненное свойство)",
                        ]
                        .contains(&marker.to_lowercase().as_str())
                    })
                    .map_or(*line, |(text, _)| text);
                Some(clean.to_owned())
            })
            .collect()
    };
    Ok(ItemSummary {
        name: name.to_owned(),
        rarity,
        level,
        tier,
        blocked,
        item_class: class,
        affixes,
        defences,
    })
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_russian_item_and_corruption() {
        let item = parse_item_summary(
            "Редкость: Редкий\nИмя\nКольцо\n--------\nУровень предмета: 80\n--------\nОсквернено",
        )
        .unwrap();
        assert_eq!(item.name, "Кольцо");
        assert_eq!(item.level, Some(80));
        assert!(item.blocked);
    }

    #[test]
    fn calculates_outcomes_from_bundled_ring_weights() {
        let item = parse_item_summary(
            "Item Class: Rings\nRarity: Normal\nGold Ring\n--------\nItem Level: 80",
        )
        .unwrap();
        let pools = craft_pools(&item);
        assert_eq!(pools[0].name, "RING");
        let request = CraftRequest {
            pool: pools[0].name.clone(),
            rarity: item.rarity.to_owned(),
            level: 80,
            tier: 0,
            mods: Vec::new(),
            tablet_limit: 2,
        };
        let actions = craft_actions(&request).unwrap();
        let action = &actions[0];
        assert_eq!(action.name, "Сфера превращения");
        assert!(action
            .chance
            .is_some_and(|chance| chance > 0.0 && chance <= 1.0));
        assert!(!action.outcomes.is_empty());
    }

    #[test]
    fn rejects_clipboard_without_item_level() {
        assert!(parse_item_summary("Rarity: Rare\nName\nRing").is_err());
    }
}

use serde::Deserialize;
use std::{
    collections::{BTreeMap, HashSet},
    sync::OnceLock,
};

#[derive(Deserialize)]
struct Aliases {
    classes: BTreeMap<String, String>,
    jewels: BTreeMap<String, String>,
    relics: BTreeMap<String, String>,
    mods: BTreeMap<String, String>,
    special_rings: Vec<String>,
}

#[derive(Deserialize)]
struct Catalog {
    classes: BTreeMap<String, String>,
    pools: BTreeMap<String, Vec<Modifier>>,
}

#[derive(Deserialize)]
struct Modifier {
    name: String,
    #[serde(rename = "type")]
    side: String,
    tiers: Vec<(u32, Option<u64>, u32, u32)>,
    #[serde(default, rename = "minMapTier")]
    min_map_tier: u32,
}

fn aliases() -> &'static Aliases {
    static ALIASES: OnceLock<Aliases> = OnceLock::new();
    ALIASES.get_or_init(|| {
        serde_json::from_str(include_str!("craft_aliases.json")).expect("valid craft aliases")
    })
}

fn catalog() -> &'static Catalog {
    static CATALOG: OnceLock<Catalog> = OnceLock::new();
    CATALOG.get_or_init(|| {
        let load = |text: &str| {
            serde_json::from_str::<Catalog>(text.trim_start_matches('\u{feff}'))
                .expect("valid craft catalog")
        };
        let mut catalog = load(include_str!("../../../../craft_mod_weights.json"));
        let eligibility = load(include_str!("../../../../craft_mod_eligibility.json"));
        catalog.classes.extend(eligibility.classes);
        catalog.pools.extend(eligibility.pools);
        catalog
    })
}

#[derive(Serialize)]
pub struct CraftPool {
    pub name: String,
    pub modifiers: Vec<CraftModifier>,
    pub matches: Vec<Vec<String>>,
}

#[derive(Serialize)]
pub struct CraftModifier {
    pub id: String,
    pub name: String,
    pub side: String,
}

impl Modifier {
    fn id(&self) -> String {
        format!("{}|{}", self.side, self.name)
    }

    fn label(&self) -> &str {
        aliases()
            .mods
            .get(&self.name.to_lowercase())
            .map_or(&self.name, String::as_str)
    }
}

fn mod_key(text: &str) -> String {
    text.to_lowercase()
        .replace('ё', "е")
        .chars()
        .filter(|ch| ch.is_alphabetic())
        .collect()
}

pub fn craft_pools(item: &ItemSummary) -> Vec<CraftPool> {
    let catalog = catalog();
    let class = item.item_class.as_str();
    let name = item.name.to_lowercase().replace("time lost ", "time-lost ");
    if (class == "Ring"
        && aliases()
            .special_rings
            .iter()
            .any(|base| name.contains(base)))
        || item.affixes.iter().any(|line| {
            let line = line.to_lowercase();
            line.contains("can roll ring modifiers") || line.contains("свойства колец")
        })
    {
        return Vec::new();
    }
    let exact = match class {
        "Tablet" => Some(item.name.to_uppercase()),
        "Relic" => aliases()
            .relics
            .iter()
            .find(|(base, _)| name.contains(base.as_str()))
            .map(|(_, id)| id.clone()),
        "Jewel" => aliases()
            .jewels
            .iter()
            .filter(|(base, _)| {
                name == **base || (item.rarity == "Волшебный" && name.contains(base.as_str()))
            })
            .max_by_key(|(base, _)| base.len())
            .map(|(_, id)| id.clone()),
        "Wand" | "Staff" => None,
        _ => Some(class.to_uppercase()),
    };
    if class == "Jewel" && exact.is_none() {
        return Vec::new();
    }
    let exact = exact.filter(|key| catalog.pools.contains_key(key));
    catalog
        .classes
        .iter()
        .filter(|(pool, owner)| {
            if let Some(exact) = &exact {
                return *pool == exact;
            }
            *owner == class
                && (item.defences.is_empty()
                    || pool
                        .split_once(" (")
                        .is_some_and(|(_, tags)| tags.trim_end_matches(')') == item.defences))
        })
        .filter_map(|(name, _)| {
            let pool = catalog.pools.get(name)?;
            let modifiers = pool
                .iter()
                .map(|modifier| CraftModifier {
                    id: modifier.id(),
                    name: modifier.label().to_owned(),
                    side: modifier.side.clone(),
                })
                .collect();
            let find = |line: &str| {
                let normalized = mod_key(line);
                pool.iter()
                    .filter(|modifier| {
                        mod_key(&modifier.name) == normalized
                            || mod_key(modifier.label()) == normalized
                    })
                    .map(Modifier::id)
                    .collect::<Vec<_>>()
            };
            let mut matches = Vec::new();
            let mut lines = item.affixes.iter().peekable();
            while let Some(line) = lines.next() {
                if let Some(next) = lines.peek() {
                    let pair = find(&format!("{line}, {next}"));
                    if pair.len() == 1 {
                        lines.next();
                        matches.push(pair);
                        continue;
                    }
                }
                matches.push(find(line));
            }
            Some(CraftPool {
                name: name.clone(),
                modifiers,
                matches,
            })
        })
        .collect()
}

#[derive(Deserialize)]
pub struct CraftRequest {
    pub pool: String,
    pub rarity: String,
    pub level: u32,
    pub tier: u32,
    pub mods: Vec<String>,
    pub tablet_limit: u32,
}

#[derive(Serialize)]
pub struct CraftAction {
    pub name: String,
    pub rarity: &'static str,
    pub chance: Option<f64>,
    pub outcomes: Vec<CraftOutcome>,
}

#[derive(Serialize)]
pub struct CraftOutcome {
    pub id: String,
    pub name: String,
    pub side: String,
    pub tiers: Vec<(u32, Option<u64>)>,
    pub weight: Option<u64>,
}

pub fn craft_actions(request: &CraftRequest) -> Result<Vec<CraftAction>, &'static str> {
    let catalog = catalog();
    let pool = catalog
        .pools
        .get(&request.pool)
        .ok_or("Неизвестный пул модификаторов.")?;
    let class = catalog.classes[&request.pool].as_str();
    let max_affixes = match class {
        "Tablet" => request.tablet_limit.clamp(2, 4) as usize,
        "Jewel" | "Abyss Jewel" => 4,
        _ => 6,
    };
    let rare_limit = if matches!(class, "Tablet" | "Jewel" | "Abyss Jewel") {
        2
    } else {
        3
    };
    let used: HashSet<_> = request.mods.iter().collect();
    let side_count = |side: &str| {
        pool.iter()
            .filter(|m| m.side == side && used.contains(&m.id()))
            .count()
    };
    let side_limit = if request.rarity == "Волшебный" {
        1
    } else {
        rare_limit
    };
    if used.len() != request.mods.len()
        || used.len() != side_count("PREFIX") + side_count("SUFFIX")
        || side_count("PREFIX") > side_limit
        || side_count("SUFFIX") > side_limit
        || used.len() > max_affixes
        || (request.rarity != "Обычный" && used.is_empty())
    {
        return Err("Набор свойств не совпадает с лимитами предмета. Сверь исходный текст и выбранные свойства.");
    }
    if used.len() == max_affixes {
        return Ok(Vec::new());
    }
    let atlas = matches!(class, "Tablet" | "Waystone");
    let magic_only =
        matches!(class, "Life Flask" | "Mana Flask" | "Charm" | "Relic") || max_affixes <= 2;
    let actions: &[(&str, &str)] = match request.rarity.as_str() {
        "Обычный" => &[("Сфера превращения", "Волшебный")],
        "Волшебный" => &[("Сфера усиления", "Волшебный"), ("Сфера царей", "Редкий")],
        "Редкий" => &[("Сфера возвышения", "Редкий")],
        _ => return Err("Неизвестная редкость предмета."),
    };
    let mut result = Vec::new();
    for &(label, rarity) in actions {
        if (rarity == "Редкий" && magic_only) || (label == "Сфера усиления" && used.len() >= 2)
        {
            continue;
        }
        let mut grades = vec![(label.to_owned(), 1)];
        if !atlas {
            let (greater, perfect) = if rarity == "Волшебный" {
                (44, 70)
            } else {
                (35, 50)
            };
            grades.extend([
                (format!("Большая {}", label.to_lowercase()), greater),
                (format!("Совершенная {}", label.to_lowercase()), perfect),
            ]);
        }
        for (name, floor) in grades
            .into_iter()
            .filter(|(_, floor)| *floor <= request.level.max(1))
        {
            let mut variants = vec![(name.clone(), None)];
            if request.rarity == "Редкий" && !atlas {
                variants.push((
                    format!("{name} + Omen of Sinistral Exaltation"),
                    Some("PREFIX"),
                ));
                variants.push((
                    format!("{name} + Omen of Dextral Exaltation"),
                    Some("SUFFIX"),
                ));
            }
            for (name, forced) in variants {
                let mut outcomes = Vec::new();
                let mut weight_known = true;
                let mut total = 0;
                let mut top = 0;
                let limit = if rarity == "Волшебный" {
                    1
                } else {
                    rare_limit
                };
                for modifier in pool {
                    let id = modifier.id();
                    if forced.is_some_and(|side| side != modifier.side)
                        || side_count(&modifier.side) >= limit
                        || used.contains(&id)
                        || modifier.min_map_tier > request.tier
                    {
                        continue;
                    }
                    let tiers: Vec<_> = modifier
                        .tiers
                        .iter()
                        .filter(|(_, weight, ilvl, spawn)| {
                            *ilvl >= floor && *spawn <= request.level.max(1) && *weight != Some(0)
                        })
                        .collect();
                    if tiers.is_empty() {
                        continue;
                    }
                    let weight: Option<u64> = tiers.iter().map(|(_, weight, _, _)| *weight).sum();
                    weight_known &= weight.is_some();
                    total += weight.unwrap_or_default();
                    top += tiers
                        .iter()
                        .filter(|(tier, ..)| *tier == 1)
                        .filter_map(|(_, weight, ..)| *weight)
                        .sum::<u64>();
                    outcomes.push(CraftOutcome {
                        id,
                        name: modifier.label().to_owned(),
                        side: modifier.side.clone(),
                        tiers: tiers
                            .iter()
                            .map(|(tier, weight, ..)| (*tier, *weight))
                            .collect(),
                        weight,
                    });
                }
                if !outcomes.is_empty() {
                    outcomes.sort_by_key(|outcome| std::cmp::Reverse(outcome.weight));
                    let chance = weight_known.then(|| {
                        if total == 0 {
                            0.0
                        } else {
                            top as f64 / total as f64
                        }
                    });
                    result.push(CraftAction {
                        name,
                        rarity,
                        chance,
                        outcomes,
                    });
                }
            }
        }
    }
    Ok(result)
}
