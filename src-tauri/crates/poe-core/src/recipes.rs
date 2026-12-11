//! Крафт-флипы: купить компоненты на бирже, собрать предмет, продать результат.

use std::collections::HashMap;
use std::sync::OnceLock;

use num_traits::ToPrimitive;
use serde::{Deserialize, Serialize};

use crate::currency::{currency_icon, currency_name, DIVINE_ORB, EXALTED_ORB};
use crate::flips::{Rate, ROUTE_VOLUME_SHARE};

/// Промежуточные валюты для покупки/продажи, если прямой пары с базой нет.
const BRIDGES: [&str; 2] = [
    "Metadata/Items/Currency/CurrencyAddModToRare",
    "Metadata/Items/Currency/CurrencyModValues",
];

#[derive(Debug, Clone, Deserialize)]
pub struct Recipe {
    pub id: String,
    pub inputs: HashMap<String, i64>,
    pub output: HashMap<String, i64>,
    #[serde(default)]
    pub action_minutes: f64,
    #[serde(default)]
    pub note: String,
}

static RECIPES: OnceLock<Vec<Recipe>> = OnceLock::new();

pub fn recipes() -> &'static [Recipe] {
    RECIPES.get_or_init(|| {
        let raw = include_str!("../../../../recipes.json").trim_start_matches('\u{feff}');
        serde_json::from_str(raw).expect("valid recipes.json")
    })
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RecipeItemDto {
    pub id: String,
    pub name: String,
    pub icon: Option<String>,
    pub qty: i64,
    /// Стоимость в базовой валюте за всё количество (за один крафт).
    pub value: Option<f64>,
    /// Через какую валюту выгоднее покупать/продавать (если не напрямую).
    pub via: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct RecipeDto {
    pub id: String,
    pub name: String,
    pub icon: Option<String>,
    pub note: String,
    /// Валюта, в которой выгоднее всего торговать этот рецепт (с учётом золота).
    pub currency_id: String,
    pub currency_name: String,
    pub currency_icon: Option<String>,
    pub inputs: Vec<RecipeItemDto>,
    pub output: RecipeItemDto,
    pub available: bool,
    pub cost: Option<f64>,
    pub revenue: Option<f64>,
    pub profit: Option<f64>,
    pub margin_pct: Option<f64>,
    pub gold_per_craft: Option<i64>,
    pub max_crafts_per_hour: Option<f64>,
    pub minutes_per_craft: Option<f64>,
    pub profit_per_hour: Option<f64>,
    pub stability_profitable: usize,
    pub stability_checked: usize,
}

/// Котировка пути `from → to`: сколько `to` за 1 `from`, лимит в `from` за час, золото за 1 `from`.
#[derive(Debug, Clone)]
struct PathQuote {
    rate: f64,
    cap_from: f64,
    gold_per_from: f64,
    via: Option<String>,
}

fn edge_quote(e: &Rate, fees: &HashMap<String, i64>) -> Option<(f64, f64, f64)> {
    let r = e.rate.to_f64()?;
    let vol = e.hourly_volume.unwrap_or(0) as f64;
    let cap = vol * (ROUTE_VOLUME_SHARE as f64) / 100.0;
    if r <= 0.0 || cap <= 0.0 {
        return None;
    }
    let fee = *fees.get(&e.get).unwrap_or(&0) as f64;
    Some((r, cap, r * fee))
}

fn best_path(
    bucket: &HashMap<(String, String), Rate>,
    from: &str,
    to: &str,
    fees: &HashMap<String, i64>,
) -> Option<PathQuote> {
    let mut best: Option<PathQuote> = None;
    let mut consider = |q: PathQuote| {
        if best.as_ref().is_none_or(|b| q.rate > b.rate) {
            best = Some(q);
        }
    };
    if let Some((r, cap, g)) = bucket.get(&(from.to_owned(), to.to_owned())).and_then(|e| edge_quote(e, fees)) {
        consider(PathQuote { rate: r, cap_from: cap, gold_per_from: g, via: None });
    }
    for mid in BRIDGES {
        if mid == from || mid == to {
            continue;
        }
        let a = bucket.get(&(from.to_owned(), mid.to_owned())).and_then(|e| edge_quote(e, fees));
        let b = bucket.get(&(mid.to_owned(), to.to_owned())).and_then(|e| edge_quote(e, fees));
        if let (Some((r1, c1, g1)), Some((r2, c2, g2))) = (a, b) {
            consider(PathQuote {
                rate: r1 * r2,
                cap_from: c1.min(c2 / r1),
                gold_per_from: g1 + r1 * g2,
                via: Some(mid.to_owned()),
            });
        }
    }
    best
}

struct Evaluation {
    inputs: Vec<(Option<f64>, Option<String>)>,
    output: (Option<f64>, Option<String>),
    cost: f64,
    revenue: f64,
    gold: f64,
    max_crafts: f64,
    minutes: f64,
}

fn evaluate(
    recipe: &Recipe,
    base: &str,
    bucket: &HashMap<(String, String), Rate>,
    fees: &HashMap<String, i64>,
) -> (Option<Evaluation>, Vec<(Option<f64>, Option<String>)>, (Option<f64>, Option<String>)) {
    let mut inputs = Vec::new();
    let mut ok = true;
    let mut cost = 0.0;
    let mut gold = 0.0;
    let mut max_crafts = f64::INFINITY;
    let mut buy_minutes: f64 = 0.0;

    for (id, qty) in sorted(&recipe.inputs) {
        let qty = qty as f64;
        let quote = if id == base {
            Some(PathQuote { rate: 1.0, cap_from: f64::INFINITY, gold_per_from: 0.0, via: None })
        } else {
            best_path(bucket, base, id, fees)
        };
        match quote {
            Some(q) => {
                let base_needed = qty / q.rate;
                cost += base_needed;
                gold += base_needed * q.gold_per_from;
                let crafts_cap = q.cap_from * q.rate / qty;
                max_crafts = max_crafts.min(crafts_cap);
                // Заявки на разные компоненты висят параллельно — берём самую долгую.
                if crafts_cap.is_finite() {
                    buy_minutes = buy_minutes.max(60.0 / crafts_cap);
                }
                inputs.push((Some(base_needed), q.via.map(|v| currency_name(&v))));
            }
            None => {
                ok = false;
                inputs.push((None, None));
            }
        }
    }

    let (out_id, out_qty) = sorted(&recipe.output).into_iter().next().unwrap_or((base, 0));
    let out_qty = out_qty as f64;
    let sell = if out_id == base {
        Some(PathQuote { rate: 1.0, cap_from: f64::INFINITY, gold_per_from: 0.0, via: None })
    } else {
        best_path(bucket, out_id, base, fees)
    };
    let (revenue, output) = match &sell {
        Some(q) => {
            let rev = out_qty * q.rate;
            gold += out_qty * q.gold_per_from;
            let crafts_cap = q.cap_from / out_qty.max(1.0);
            max_crafts = max_crafts.min(crafts_cap);
            if crafts_cap.is_finite() {
                buy_minutes += 60.0 / crafts_cap;
            }
            (rev, (Some(rev), q.via.as_ref().map(|v| currency_name(v))))
        }
        None => {
            ok = false;
            (0.0, (None, None))
        }
    };

    if !ok || out_qty <= 0.0 {
        return (None, inputs, output);
    }
    let eval = Evaluation {
        inputs: inputs.clone(),
        output: output.clone(),
        cost,
        revenue,
        gold,
        max_crafts,
        minutes: buy_minutes + recipe.action_minutes,
    };
    (Some(eval), inputs, output)
}

fn sorted(map: &HashMap<String, i64>) -> Vec<(&str, i64)> {
    let mut v: Vec<(&str, i64)> = map.iter().map(|(k, q)| (k.as_str(), *q)).collect();
    v.sort();
    v
}

fn item(id: &str, qty: i64, value: Option<f64>, via: Option<String>) -> RecipeItemDto {
    RecipeItemDto {
        id: id.to_owned(),
        name: currency_name(id),
        icon: currency_icon(id),
        qty,
        value,
        via,
    }
}

pub fn compute_recipes(
    base: &str,
    latest: &HashMap<(String, String), Rate>,
    check_history: &HashMap<i64, HashMap<(String, String), Rate>>,
    fees: &HashMap<String, i64>,
) -> Vec<RecipeDto> {
    let mut candidates = vec![base];
    for c in [DIVINE_ORB, EXALTED_ORB] {
        if !candidates.contains(&c) {
            candidates.push(c);
        }
    }

    let mut out: Vec<RecipeDto> = recipes()
        .iter()
        .map(|recipe| {
            // Выбираем валюту расчёта с наименьшими затратами золота (дорогие крафты — в Divine, не в Exalted).
            let mut chosen_cur = base;
            let mut chosen_eval: Option<Evaluation> = None;
            let mut chosen_inputs = Vec::new();
            let mut chosen_output = (None, None);
            for &cur in &candidates {
                let (ev, ins, out_item) = evaluate(recipe, cur, latest, fees);
                let better = match (&chosen_eval, &ev) {
                    (None, Some(_)) => true,
                    (Some(old), Some(new)) => new.gold < old.gold * 0.9,
                    (None, None) if cur == base => true,
                    _ => false,
                };
                if better {
                    chosen_cur = cur;
                    chosen_eval = ev;
                    chosen_inputs = ins;
                    chosen_output = out_item;
                }
            }
            let eval = chosen_eval;
            let inputs = chosen_inputs;
            let output = chosen_output;
            let (stability_profitable, stability_checked) = check_history.values().fold((0, 0), |(p, c), bucket| {
                match evaluate(recipe, chosen_cur, bucket, fees).0 {
                    Some(e) => (p + usize::from(e.revenue > e.cost), c + 1),
                    None => (p, c),
                }
            });
            let (out_id, out_qty) = sorted(&recipe.output).into_iter().next().unwrap_or((chosen_cur, 0));
            let input_dtos = sorted(&recipe.inputs)
                .into_iter()
                .zip(eval.as_ref().map(|e| e.inputs.clone()).unwrap_or(inputs))
                .map(|((id, qty), (value, via))| item(id, qty, value, via))
                .collect();
            let (out_value, out_via) = eval.as_ref().map(|e| e.output.clone()).unwrap_or(output);
            let output_dto = item(out_id, out_qty, out_value, out_via);

            let mut dto = RecipeDto {
                id: recipe.id.clone(),
                name: currency_name(out_id),
                icon: currency_icon(out_id),
                note: recipe.note.clone(),
                currency_id: chosen_cur.to_owned(),
                currency_name: currency_name(chosen_cur),
                currency_icon: currency_icon(chosen_cur),
                inputs: input_dtos,
                output: output_dto,
                available: eval.is_some(),
                cost: None,
                revenue: None,
                profit: None,
                margin_pct: None,
                gold_per_craft: None,
                max_crafts_per_hour: None,
                minutes_per_craft: None,
                profit_per_hour: None,
                stability_profitable,
                stability_checked,
            };
            if let Some(e) = eval {
                let profit = e.revenue - e.cost;
                dto.cost = Some(e.cost);
                dto.revenue = Some(e.revenue);
                dto.profit = Some(profit);
                dto.margin_pct = (e.cost > 0.0).then(|| profit / e.cost * 100.0);
                dto.gold_per_craft = Some(e.gold.ceil() as i64);
                dto.max_crafts_per_hour = e.max_crafts.is_finite().then_some(e.max_crafts);
                dto.minutes_per_craft = Some(e.minutes);
                // Прибыль в час с учётом лимита рынка: не больше max_crafts крафтов в час.
                let crafts_per_hour = if e.minutes > 0.0 { (60.0 / e.minutes).min(e.max_crafts) } else { e.max_crafts };
                dto.profit_per_hour = crafts_per_hour.is_finite().then_some(profit * crafts_per_hour);
            }
            dto
        })
        .collect();
    out.sort_by(|a, b| {
        b.available
            .cmp(&a.available)
            .then(b.profit_per_hour.unwrap_or(f64::MIN).total_cmp(&a.profit_per_hour.unwrap_or(f64::MIN)))
    });
    out
}
