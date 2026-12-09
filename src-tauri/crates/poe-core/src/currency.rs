use std::collections::HashMap;
use std::sync::OnceLock;

use serde::Deserialize;

pub const EXALTED_ORB: &str = "Metadata/Items/Currency/CurrencyAddModToRare";
pub const DIVINE_ORB: &str = "Metadata/Items/Currency/CurrencyModValues";

#[derive(Debug, Deserialize)]
struct RussianNamesFile {
    by_id: HashMap<String, String>,
    by_name: HashMap<String, String>,
}

#[derive(Debug, Deserialize)]
struct GoldFeesFile {
    rates: HashMap<String, i64>,
}

static BUNDLED_NAMES: OnceLock<HashMap<String, String>> = OnceLock::new();
static RUSSIAN_NAMES: OnceLock<RussianNamesFile> = OnceLock::new();
static BUNDLED_ART: OnceLock<HashMap<String, String>> = OnceLock::new();
static GOLD_FEES: OnceLock<HashMap<String, i64>> = OnceLock::new();

fn bundled_names() -> &'static HashMap<String, String> {
    BUNDLED_NAMES.get_or_init(|| {
        let raw = include_str!("../../../../currency_names.json").trim_start_matches('\u{feff}');
        serde_json::from_str(raw).expect("valid currency_names.json")
    })
}

fn russian_names() -> &'static RussianNamesFile {
    RUSSIAN_NAMES.get_or_init(|| {
        let raw = include_str!("../../../../currency_names_ru.json").trim_start_matches('\u{feff}');
        serde_json::from_str(raw).expect("valid currency_names_ru.json")
    })
}

fn bundled_art() -> &'static HashMap<String, String> {
    BUNDLED_ART.get_or_init(|| {
        let raw = include_str!("../../../../currency_art.json").trim_start_matches('\u{feff}');
        serde_json::from_str(raw).expect("valid currency_art.json")
    })
}

pub fn gold_fees_map() -> &'static HashMap<String, i64> {
    GOLD_FEES.get_or_init(|| {
        let raw = include_str!("../../../../currency_gold_fees.json").trim_start_matches('\u{feff}');
        let parsed: GoldFeesFile = serde_json::from_str(raw).expect("valid currency_gold_fees.json");
        parsed.rates
    })
}

pub fn gold_fee(item: &str) -> Option<i64> {
    gold_fees_map().get(item).copied()
}

fn currency_art_entry(key: &str) -> Option<(&'static str, &'static str, Option<&'static str>)> {
    match key {
        "CurrencyModValues" => Some(("Divine Orb", "Currency/CurrencyModValues", Some("2986e220b3"))),
        "CurrencyAddModToRare" => Some(("Exalted Orb", "Currency/CurrencyAddModToRare", Some("ad7c366789"))),
        "CurrencyRerollRare" => Some(("Chaos Orb", "Currency/CurrencyRerollRare", Some("c0ca392a78"))),
        "CurrencyDuplicate" => Some(("Mirror of Kalandra", "Currency/CurrencyDuplicate", Some("26bc31680e"))),
        "AnnullOrb" => Some(("Orb of Annulment", "Currency/AnnullOrb", Some("2daba8ccca"))),
        "CurrencyVaal" | "CurrencyCorrupt" => Some(("Vaal Orb", "Currency/CurrencyVaal", Some("72bc84396c"))),
        "HinekorasLock" => Some(("Hinekora's Lock", "Currency/HinekorasLock", Some("ab2163ae06"))),
        "CurrencyAddSkillGemSocket4" => Some(("Greater Jeweller's Orb", "Currency/CurrencyRerollSocketNumbers02", Some("7dd6ee75be"))),
        "CurrencyAddSkillGemSocket5" => Some(("Perfect Jeweller's Orb", "Currency/CurrencyRerollSocketNumbers03", Some("ac6398e6a0"))),
        "OmenOnDeathPreventExpLoss" => Some(("Omen of Amelioration", "Currency/Omens/VoodooOmens3Blue", None)),
        "OmenOnAnnulRemoveAbyssMod" => Some(("Omen of Light", "Currency/Omens/OmenOnAnnulRemoveAbyssMod", Some("eb39bcb3d7"))),
        "OmenOnChaosPrefix" => Some(("Omen of Sinistral Erasure", "Currency/Omens/VoodooOmens2Dark", Some("0cfa6959be"))),
        "OmenOnAbyssRerollOptions" => Some(("Omen of Abyssal Echoes", "Currency/Omens/OmenOnAbyssRerollOptions", Some("9690f99016"))),
        "RuneUpgrade" => Some(("Masterwork Rune", "Currency/Expedition2/UpgradeRune", Some("3f224b0821"))),
        "SupportGemGarukhansResolve" => Some(("Garukhan's Resolve", "Gems/New/NewSupport/Lineage/Garukhan", Some("392773e9fd"))),
        "SkillGemUncut" => Some(("Uncut Skill Gem", "Gems/UncutSkillGem", None)),
        "ReservationGemUncut" => Some(("Uncut Spirit Gem", "Gems/UncutSkillGemBuff", None)),
        "SupportGemUncut" => Some(("Uncut Support Gem", "Gems/UncutSupportGem", Some("d1ffe1c951"))),
        _ => None,
    }
}

fn split_uncut_gem(key: &str) -> Option<(&str, &str)> {
    for prefix in ["SkillGemUncut", "ReservationGemUncut", "SupportGemUncut"] {
        if let Some(rest) = key.strip_prefix(prefix) {
            if !rest.is_empty() && rest.chars().all(|c| c.is_ascii_digit()) {
                return Some((prefix, rest));
            }
        }
    }
    None
}

fn currency_details(item: &str) -> (String, Option<&'static str>, Option<&'static str>) {
    let key = item.rsplit('/').next().unwrap_or(item);
    if let Some((prefix, level)) = split_uncut_gem(key) {
        if let Some((name, path, sig)) = currency_art_entry(prefix) {
            return (format!("{name} (Level {level})"), Some(path), sig);
        }
    }
    if let Some((name, path, sig)) = currency_art_entry(key) {
        return (name.to_string(), Some(path), sig);
    }
    (key.to_string(), None, None)
}

fn split_camel_words(input: &str) -> String {
    let replaced = input.replace('_', " ");
    let chars: Vec<char> = replaced.chars().collect();
    let mut out = String::with_capacity(replaced.len() + 8);
    for (i, &c) in chars.iter().enumerate() {
        if i > 0 {
            let prev = chars[i - 1];
            let next = chars.get(i + 1).copied();
            let boundary = ((prev.is_ascii_lowercase() || prev.is_ascii_digit()) && c.is_ascii_uppercase())
                || (prev.is_ascii_uppercase()
                    && c.is_ascii_uppercase()
                    && next.is_some_and(|n| n.is_ascii_lowercase()))
                || (prev.is_ascii_alphabetic() && c.is_ascii_digit());
            if boundary {
                out.push(' ');
            }
        }
        out.push(c);
    }
    out.split_whitespace().collect::<Vec<_>>().join(" ")
}

pub fn english_currency_name(item: &str) -> String {
    if let Some(name) = bundled_names().get(item) {
        return name.clone();
    }
    let (label, path, _) = currency_details(item);
    if path.is_some() {
        return label;
    }
    split_camel_words(&label)
}

pub fn currency_name(item: &str) -> String {
    let labels = russian_names();
    if let Some(name) = labels.by_id.get(item) {
        return name.clone();
    }
    let english = english_currency_name(item);
    let key = english
        .split_whitespace()
        .collect::<Vec<_>>()
        .join(" ")
        .to_lowercase();
    labels.by_name.get(&key).cloned().unwrap_or(english)
}

pub fn currency_icon(item: &str) -> Option<String> {
    if let Some(bundled) = bundled_art().get(item) {
        return Some(bundled.clone());
    }
    let (_, path, signature) = currency_details(item);
    let path = path?;
    if signature.is_none() {
        return Some(format!("https://cdn.poe2db.tw/image/Art/2DItems/{path}.webp"));
    }
    None
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn resolves_russian_names_and_gold_fees() {
        assert_eq!(currency_name(EXALTED_ORB), "Сфера возвышения");
        assert_eq!(currency_name(DIVINE_ORB), "Божественная сфера");
        assert_eq!(gold_fee(EXALTED_ORB), Some(120));
        assert!(currency_icon(EXALTED_ORB).is_some());
    }

    #[test]
    fn formats_fallback_camel_case_names() {
        assert_eq!(
            english_currency_name("Metadata/Items/Currency/SkillGemUncut19"),
            "Uncut Skill Gem (Level 19)"
        );
        assert_eq!(
            split_camel_words("SomeCustomOrb2"),
            "Some Custom Orb 2"
        );
    }
}
