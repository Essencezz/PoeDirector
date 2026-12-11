use std::cmp::Ordering;
use std::collections::{HashMap, HashSet, VecDeque};

use num_bigint::BigInt;
use num_rational::BigRational;
use num_traits::{One, ToPrimitive, Zero};
use rusqlite::{params, Connection, TransactionBehavior};
use serde::{Deserialize, Serialize};
use serde_json::Value;

use crate::currency::{currency_icon, currency_name, gold_fees_map, EXALTED_ORB};
use crate::error::CoreError;
use crate::sources::now_epoch;
use crate::storage::{get_preference, save_preference};

/// Доля часового объёма пары, которую может забрать наша заявка примерно за час.
pub const ROUTE_VOLUME_SHARE: i64 = 20;
pub const ROUTE_CHECK_HOURS: i64 = 4;
pub const CAPITAL_VARIATION: i64 = 15;
pub const DEFAULT_ROUTE_LIMIT: usize = 15;

#[derive(Debug, Clone, Copy, Serialize, Deserialize, PartialEq, Eq, Default)]
#[serde(rename_all = "snake_case")]
pub enum SortMode {
    #[default]
    Optimal,
    Profit,
    Margin,
    Gold,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FlipRequest {
    pub league: String,
    pub capital: i64,
    pub base: Option<String>,
    pub max_steps: usize,
    pub sort_mode: SortMode,
    pub gold_budget: Option<i64>,
    pub blacklist: Option<Vec<String>>,
}

#[derive(Debug, Clone, Serialize, Deserialize, PartialEq, Eq)]
pub struct CurrencyOption {
    pub id: String,
    pub name: String,
    pub icon: Option<String>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FlipStepDto {
    pub give_id: String,
    pub give_name: String,
    pub give_icon: Option<String>,
    pub get_id: String,
    pub get_name: String,
    pub get_icon: Option<String>,
    pub paid: i64,
    pub received: i64,
    pub rate: f64,
    pub hourly_volume: Option<i64>,
    pub price_change_pct: Option<f64>,
    pub gold_cost: Option<i64>,
    pub break_even_received: Option<i64>,
    pub est_minutes: Option<f64>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FlipRouteDto {
    pub index: usize,
    pub spent: i64,
    pub final_amount: i64,
    pub profit: i64,
    pub margin_pct: f64,
    pub base_id: String,
    pub base_name: String,
    pub total_gold: Option<i64>,
    pub gold_partial: bool,
    pub risk_level: usize,
    pub risk_label: String,
    pub stability_profitable: usize,
    pub stability_checked: usize,
    pub profit_per_10k_gold: Option<f64>,
    pub est_minutes: Option<f64>,
    pub profit_per_hour: Option<f64>,
    pub steps: Vec<FlipStepDto>,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct FlipResponse {
    pub league: String,
    pub boundary: i64,
    pub price_hour: Option<i64>,
    pub has_market_data: bool,
    pub currencies: Vec<CurrencyOption>,
    pub base: String,
    pub blacklist: Vec<String>,
    pub routes: Vec<FlipRouteDto>,
    pub recipes: Vec<crate::recipes::RecipeDto>,
}

#[derive(Debug, Clone)]
pub struct Rate {
    pub give: String,
    pub get: String,
    pub rate: BigRational,
    pub seen: i64,
    pub max_input: Option<i64>,
    pub hourly_volume: Option<i64>,
    pub price_change: Option<BigRational>,
}

#[derive(Debug, Clone)]
pub struct MarketRow {
    pub item: String,
    pub unit: String,
    pub seen: i64,
    pub raw: String,
}

fn rat(n: i64, d: i64) -> BigRational {
    BigRational::new(BigInt::from(n), BigInt::from(d))
}

fn json_number_to_bigint(val: &Value) -> Option<BigInt> {
    if let Some(i) = val.as_i64() {
        return Some(BigInt::from(i));
    }
    if let Some(u) = val.as_u64() {
        return Some(BigInt::from(u));
    }
    if let Some(f) = val.as_f64() {
        if f.is_finite() && f >= 0.0 {
            return Some(BigInt::from(f.round() as i64));
        }
    }
    None
}

fn floor_mul(amount: i64, rate: &BigRational) -> Option<i64> {
    let prod = BigRational::from_integer(BigInt::from(amount)) * rate;
    prod.floor().to_integer().to_i64()
}

pub fn historical_rates(markets: &[MarketRow]) -> Vec<Rate> {
    let mut out = Vec::with_capacity(markets.len() * 2);
    for market in markets {
        let Ok(raw_val) = serde_json::from_str::<Value>(&market.raw) else {
            continue;
        };
        let Some(volumes) = raw_val.get("volume_traded").and_then(Value::as_object) else {
            continue;
        };
        let Some(paid_big) = volumes.get(&market.item).and_then(json_number_to_bigint) else {
            continue;
        };
        let Some(received_big) = volumes.get(&market.unit).and_then(json_number_to_bigint) else {
            continue;
        };
        if market.item == market.unit || paid_big.is_zero() || received_big.is_zero() {
            continue;
        }
        let paid_i64 = paid_big.to_i64().unwrap_or(i64::MAX);
        let received_i64 = received_big.to_i64().unwrap_or(i64::MAX);
        let rate = BigRational::new(received_big.clone(), paid_big.clone());
        let inv_rate = BigRational::new(paid_big, received_big);

        out.push(Rate {
            give: market.item.clone(),
            get: market.unit.clone(),
            rate,
            seen: market.seen,
            max_input: Some(paid_i64),
            hourly_volume: None,
            price_change: None,
        });
        out.push(Rate {
            give: market.unit.clone(),
            get: market.item.clone(),
            rate: inv_rate,
            seen: market.seen,
            max_input: Some(received_i64),
            hourly_volume: None,
            price_change: None,
        });
    }
    out
}

pub fn route_market_history(
    markets: &[MarketRow],
    boundary: i64,
    hours: i64,
) -> HashMap<i64, HashMap<(String, String), Rate>> {
    let mut history: HashMap<i64, HashMap<(String, String), Rate>> = (1..=hours)
        .map(|offset| (boundary - 3600 * offset, HashMap::new()))
        .collect();

    let mut prices: HashMap<(i64, String, String), Rate> = HashMap::new();
    for edge in historical_rates(markets) {
        prices.insert((edge.seen, edge.give.clone(), edge.get.clone()), edge);
    }

    let two = BigRational::from_integer(BigInt::from(2));
    let base_discount = rat(1, 100);
    let unknown_discount = rat(3, 100);
    let max_vol_discount = rat(5, 100);

    for ((hour, give, get), latest) in &prices {
        if !history.contains_key(hour) {
            continue;
        }
        let previous = prices.get(&(hour - 3600, give.clone(), get.clone()));
        let change = previous.map(|prev| &latest.rate / &prev.rate - BigRational::one());
        // Скидка: базовая 1% + половина часового изменения курса (до 5%),
        // без истории — консервативные 3%.
        let discount = match &change {
            Some(chg) => {
                let abs_chg = if chg < &BigRational::zero() { -chg } else { chg.clone() };
                &base_discount + (abs_chg / &two).min(max_vol_discount.clone())
            }
            None => unknown_discount.clone(),
        };
        let mut safe_rate = &latest.rate * (BigRational::one() - discount);
        if let Some(prev) = previous {
            if latest.rate > prev.rate {
                let avg = (&latest.rate + &prev.rate) / &two;
                if avg < safe_rate {
                    safe_rate = avg;
                }
            }
        }
        let volume = latest.max_input.unwrap_or(0);
        let max_input = volume.saturating_mul(ROUTE_VOLUME_SHARE) / 100;
        if let Some(bucket) = history.get_mut(hour) {
            bucket.insert(
                (give.clone(), get.clone()),
                Rate {
                    give: give.clone(),
                    get: get.clone(),
                    rate: safe_rate,
                    seen: *hour,
                    max_input: Some(max_input),
                    hourly_volume: Some(volume),
                    price_change: change,
                },
            );
        }
    }

    history
}

pub fn route_risk_level(steps: &[(Rate, i64, i64)]) -> usize {
    let spent = steps[0].1;
    let final_amt = steps.last().map(|s| s.2).unwrap_or(spent);
    let margin = BigRational::new(BigInt::from(final_amt - spent), BigInt::from(spent));
    let margin_limits = [rat(1, 10), rat(1, 20), rat(3, 100)];
    let margin_risk = margin_limits.iter().filter(|lim| &margin <= *lim).count();

    let change_limits = [rat(1, 20), rat(1, 10), rat(1, 5)];
    let market_risk = steps
        .iter()
        .map(|(edge, _, _)| match &edge.price_change {
            None => 2,
            Some(chg) => {
                let abs_chg = if chg < &BigRational::zero() {
                    -chg
                } else {
                    chg.clone()
                };
                change_limits.iter().filter(|lim| abs_chg > **lim).count()
            }
        })
        .max()
        .unwrap_or(0);

    margin_risk.max(market_risk)
}

pub fn replay_route(
    path: &[&Rate],
    amount: i64,
    rates: &HashMap<(String, String), Rate>,
    gold_budget: Option<i64>,
    gold_fees: &HashMap<String, i64>,
) -> (Vec<(Rate, i64, i64)>, Option<&'static str>) {
    replay_pairs(path.iter().map(|step| (step.give.as_str(), step.get.as_str())), amount, rates, gold_budget, gold_fees)
}

fn replay_pairs<'a>(
    path: impl ExactSizeIterator<Item = (&'a str, &'a str)>,
    mut amount: i64,
    rates: &HashMap<(String, String), Rate>,
    gold_budget: Option<i64>,
    gold_fees: &HashMap<String, i64>,
) -> (Vec<(Rate, i64, i64)>, Option<&'static str>) {
    let mut steps = Vec::with_capacity(path.len());
    let mut gold: i64 = 0;
    for (give, get) in path {
        let Some(edge) = rates.get(&(give.to_owned(), get.to_owned())) else {
            return (steps, Some("missing"));
        };
        if let Some(max_in) = edge.max_input {
            if amount > max_in {
                return (steps, Some("volume"));
            }
        }
        let Some(received) = floor_mul(amount, &edge.rate) else {
            return (steps, Some("overflow"));
        };
        if received <= 0 {
            return (steps, Some("zero"));
        }
        gold = gold.saturating_add(received.saturating_mul(*gold_fees.get(&edge.get).unwrap_or(&0)));
        if let Some(budget) = gold_budget {
            if gold > budget {
                return (steps, Some("gold"));
            }
        }
        steps.push((edge.clone(), amount, received));
        amount = received;
    }
    (steps, None)
}

pub fn route_stability(
    path: &[&Rate],
    spent: i64,
    history: &HashMap<i64, HashMap<(String, String), Rate>>,
    gold_budget: Option<i64>,
    gold_fees: &HashMap<String, i64>,
) -> (usize, usize) {
    let mut profitable = 0usize;
    let mut checked = 0usize;
    for rates in history.values() {
        if path
            .iter()
            .any(|edge| !rates.contains_key(&(edge.give.clone(), edge.get.clone())))
        {
            continue;
        }
        checked += 1;
        let (steps, failure) = replay_route(path, spent, rates, gold_budget, gold_fees);
        if failure.is_none() && steps.last().is_some_and(|s| s.2 > spent) {
            profitable += 1;
        }
    }
    (profitable, checked)
}

pub fn break_even_step(steps: &[(Rate, i64, i64)]) -> (usize, i64, i64) {
    let mut needed = BigInt::from(steps[0].1);
    let mut best_ratio = BigRational::new(BigInt::from(-1), BigInt::from(1));
    let mut best = (0usize, 0i64, 0i64);

    for index in (0..steps.len()).rev() {
        let (ref edge, paid, received) = steps[index];
        let ratio = BigRational::new(needed.clone(), BigInt::from(received));
        let needed_i64 = needed.to_i64().unwrap_or(i64::MAX);
        if ratio > best_ratio || (ratio == best_ratio && index > best.0) {
            best_ratio = ratio;
            best = (index, paid, needed_i64);
        }
        let denom = edge.rate.denom();
        let numer = edge.rate.numer();
        needed = (needed * denom + numer - BigInt::from(1)) / numer;
    }
    best
}

/// Ожидаемое время исполнения шага (в минутах) при заявке по рынку.
pub fn step_minutes(edge: &Rate, paid: i64) -> Option<f64> {
    let volume = edge.hourly_volume.filter(|v| *v > 0)?;
    Some(paid as f64 * 60.0 * 100.0 / (volume as f64 * ROUTE_VOLUME_SHARE as f64))
}

pub fn route_minutes(steps: &[(Rate, i64, i64)]) -> Option<f64> {
    steps.iter().map(|(e, paid, _)| step_minutes(e, *paid)).sum()
}

pub fn step_gold_costs(steps: &[(Rate, i64, i64)], gold_fees: &HashMap<String, i64>) -> Vec<Option<i64>> {
    steps
        .iter()
        .map(|(edge, _, received)| gold_fees.get(&edge.get).map(|fee| fee.saturating_mul(*received)))
        .collect()
}

#[derive(Debug, Clone)]
enum RankKey {
    GoldKnown {
        neg_profit_per_gold: BigRational,
        neg_profit: i64,
        len: usize,
    },
    GoldUnknown {
        neg_profit: i64,
        neg_margin: BigRational,
        len: usize,
    },
    Optimal {
        neg_score: BigRational,
        risk: usize,
        neg_profit: i64,
        len: usize,
    },
    Margin {
        neg_margin: BigRational,
        neg_profit: i64,
        len: usize,
    },
    Profit {
        neg_profit: i64,
        neg_margin: BigRational,
        len: usize,
    },
}

impl PartialEq for RankKey {
    fn eq(&self, other: &Self) -> bool {
        self.cmp(other) == Ordering::Equal
    }
}
impl Eq for RankKey {}
impl PartialOrd for RankKey {
    fn partial_cmp(&self, other: &Self) -> Option<Ordering> {
        Some(self.cmp(other))
    }
}
impl Ord for RankKey {
    fn cmp(&self, other: &Self) -> Ordering {
        match (self, other) {
            (
                RankKey::GoldKnown {
                    neg_profit_per_gold: a1,
                    neg_profit: a2,
                    len: a3,
                },
                RankKey::GoldKnown {
                    neg_profit_per_gold: b1,
                    neg_profit: b2,
                    len: b3,
                },
            ) => a1.cmp(b1).then(a2.cmp(b2)).then(a3.cmp(b3)),
            (RankKey::GoldKnown { .. }, RankKey::GoldUnknown { .. }) => Ordering::Less,
            (RankKey::GoldUnknown { .. }, RankKey::GoldKnown { .. }) => Ordering::Greater,
            (
                RankKey::GoldUnknown {
                    neg_profit: a1,
                    neg_margin: a2,
                    len: a3,
                },
                RankKey::GoldUnknown {
                    neg_profit: b1,
                    neg_margin: b2,
                    len: b3,
                },
            ) => a1.cmp(b1).then(a2.cmp(b2)).then(a3.cmp(b3)),
            (
                RankKey::Optimal {
                    neg_score: a1,
                    risk: a2,
                    neg_profit: a3,
                    len: a4,
                },
                RankKey::Optimal {
                    neg_score: b1,
                    risk: b2,
                    neg_profit: b3,
                    len: b4,
                },
            ) => a1.cmp(b1).then(a2.cmp(b2)).then(a3.cmp(b3)).then(a4.cmp(b4)),
            (
                RankKey::Margin {
                    neg_margin: a1,
                    neg_profit: a2,
                    len: a3,
                },
                RankKey::Margin {
                    neg_margin: b1,
                    neg_profit: b2,
                    len: b3,
                },
            ) => a1.cmp(b1).then(a2.cmp(b2)).then(a3.cmp(b3)),
            (
                RankKey::Profit {
                    neg_profit: a1,
                    neg_margin: a2,
                    len: a3,
                },
                RankKey::Profit {
                    neg_profit: b1,
                    neg_margin: b2,
                    len: b3,
                },
            ) => a1.cmp(b1).then(a2.cmp(b2)).then(a3.cmp(b3)),
            _ => Ordering::Equal,
        }
    }
}

pub type RouteResult = (i64, i64, Vec<(Rate, i64, i64)>);

struct Solver<'a> {
    base: &'a str,
    max_steps: usize,
    limit: usize,
    sort_mode: SortMode,
    gold_budget: Option<i64>,
    gold_fees: &'a HashMap<String, i64>,
    history: Option<&'a HashMap<i64, HashMap<(String, String), Rate>>>,
    minimum: i64,
    distance: HashMap<String, usize>,
    outgoing_cache: Vec<HashMap<String, Vec<(BigRational, Rate)>>>,
    stability_cache: HashMap<(Vec<(String, String)>, i64), BigRational>,
    best: Vec<(RankKey, RouteResult)>,
}

impl<'a> Solver<'a> {
    fn risk_weight(level: usize) -> BigRational {
        match level {
            0 => rat(1, 1),
            1 => rat(7, 10),
            2 => rat(4, 10),
            _ => rat(15, 100),
        }
    }

    fn stability_weight(&mut self, steps: &[&Rate], spent: i64) -> BigRational {
        let Some(history) = self.history else {
            return BigRational::one();
        };
        if history.is_empty() {
            return BigRational::one();
        }
        let key = (
            steps
                .iter()
                .map(|e| (e.give.clone(), e.get.clone()))
                .collect::<Vec<_>>(),
            spent,
        );
        if let Some(cached) = self.stability_cache.get(&key) {
            return cached.clone();
        }
        let (profitable, _) =
            route_stability(steps, spent, history, self.gold_budget, self.gold_fees);
        let weight = BigRational::new(
            BigInt::from(1 + profitable),
            BigInt::from(1 + history.len()),
        );
        self.stability_cache.insert(key, weight.clone());
        weight
    }

    fn ranking(&mut self, result: &RouteResult) -> RankKey {
        let (final_amt, spent, steps) = result;
        let profit = final_amt - spent;
        let margin = BigRational::new(BigInt::from(profit), BigInt::from(*spent));
        match self.sort_mode {
            SortMode::Gold => {
                let costs = step_gold_costs(steps, self.gold_fees);
                if costs.iter().all(Option::is_some) {
                    let gold: i64 = costs.iter().flatten().sum();
                    if gold > 0 {
                        return RankKey::GoldKnown {
                            neg_profit_per_gold: -BigRational::new(
                                BigInt::from(profit),
                                BigInt::from(gold),
                            ),
                            neg_profit: -profit,
                            len: steps.len(),
                        };
                    }
                }
                RankKey::GoldUnknown {
                    neg_profit: -profit,
                    neg_margin: -margin,
                    len: steps.len(),
                }
            }
            SortMode::Optimal => {
                let risk = route_risk_level(steps);
                let refs: Vec<&Rate> = steps.iter().map(|(e, _, _)| e).collect();
                let stability = self.stability_weight(&refs, *spent);
                // Вес времени ≤ 1: быстрые маршруты выше (прибыль в час).
                let minutes = route_minutes(steps).unwrap_or(120.0);
                let time_weight = BigRational::new(
                    BigInt::from(60),
                    BigInt::from(60 + minutes.ceil() as i64),
                );
                let score = BigRational::from_integer(BigInt::from(profit))
                    * Self::risk_weight(risk)
                    * stability
                    * time_weight;
                RankKey::Optimal {
                    neg_score: -score,
                    risk,
                    neg_profit: -profit,
                    len: steps.len(),
                }
            }
            SortMode::Margin => RankKey::Margin {
                neg_margin: -margin,
                neg_profit: -profit,
                len: steps.len(),
            },
            SortMode::Profit => RankKey::Profit {
                neg_profit: -profit,
                neg_margin: -margin,
                len: steps.len(),
            },
        }
    }

    fn quote(&self, route: &[Rate], mut amount: i64) -> Option<(i64, Vec<(Rate, i64, i64)>)> {
        let mut steps = Vec::with_capacity(route.len());
        let mut gold: i64 = 0;
        for edge in route {
            if let Some(max_in) = edge.max_input {
                if amount > max_in {
                    return None;
                }
            }
            let received = floor_mul(amount, &edge.rate)?;
            gold = gold.saturating_add(
                received.saturating_mul(*self.gold_fees.get(&edge.get).unwrap_or(&0)),
            );
            if let Some(budget) = self.gold_budget {
                if gold > budget {
                    return None;
                }
            }
            steps.push((edge.clone(), amount, received));
            amount = received;
        }
        Some((amount, steps))
    }

    fn best_quote(&mut self, route: &[Rate], upper: i64, rate: &BigRational) -> Option<(RankKey, RouteResult)> {
        let mut chosen: Option<(RankKey, RouteResult)> = None;
        let mut intervals = vec![(self.minimum, upper)];
        let one = BigRational::one();

        while let Some((low, high)) = intervals.pop() {
            let (final_amt, steps) = self.quote(route, high)?;
            if final_amt > high {
                let candidate = (final_amt, high, steps);
                let rank = self.ranking(&candidate);
                if chosen.as_ref().is_none_or(|(cr, _)| rank < *cr) {
                    chosen = Some((rank, candidate));
                }
            }
            if low == high {
                continue;
            }
            let remaining_high = high - 1;
            let rate_minus_one = rate - &one;
            let profit_bound = BigRational::from_integer(BigInt::from(final_amt - low))
                .min(BigRational::from_integer(BigInt::from(remaining_high)) * &rate_minus_one);
            if profit_bound <= BigRational::zero() {
                continue;
            }
            let margin_bound = BigRational::new(BigInt::from(final_amt - low), BigInt::from(low))
                .min(rate_minus_one);

            if let Some((chosen_rank, _)) = &chosen {
                let skip = match (self.sort_mode, chosen_rank) {
                    (
                        SortMode::Gold,
                        RankKey::GoldKnown {
                            neg_profit_per_gold,
                            ..
                        },
                    ) => {
                        let (_, low_steps) = self.quote(route, low)?;
                        let min_gold: i64 = step_gold_costs(&low_steps, self.gold_fees)
                            .into_iter()
                            .flatten()
                            .sum::<i64>()
                            .max(1);
                        let bound_per_gold = &profit_bound / BigRational::from_integer(BigInt::from(min_gold));
                        bound_per_gold < -neg_profit_per_gold
                    }
                    (SortMode::Gold, RankKey::GoldUnknown { neg_profit, .. }) => {
                        profit_bound < BigRational::from_integer(BigInt::from(-neg_profit))
                    }
                    (SortMode::Optimal, RankKey::Optimal { neg_score, .. }) => {
                        profit_bound < -neg_score
                    }
                    (
                        SortMode::Margin,
                        RankKey::Margin {
                            neg_margin,
                            neg_profit,
                            ..
                        },
                    ) => {
                        (-margin_bound.clone(), -profit_bound.clone())
                            >= (neg_margin.clone(), BigRational::from_integer(BigInt::from(*neg_profit)))
                    }
                    (
                        SortMode::Profit,
                        RankKey::Profit {
                            neg_profit,
                            neg_margin,
                            ..
                        },
                    ) => {
                        (-profit_bound.clone(), -margin_bound.clone())
                            >= (BigRational::from_integer(BigInt::from(*neg_profit)), neg_margin.clone())
                    }
                    _ => false,
                };
                if skip {
                    continue;
                }
            }

            let middle = (low + remaining_high) / 2;
            intervals.push((low, middle));
            if middle < remaining_high {
                intervals.push((middle + 1, remaining_high));
            }
        }
        chosen
    }

    fn walk(
        &mut self,
        currency: &str,
        balance: i64,
        visited: &mut HashSet<String>,
        route: &mut Vec<Rate>,
        rate: &BigRational,
        upper: i64,
    ) {
        let remaining = self.max_steps - route.len() - 1;
        let options = self
            .outgoing_cache
            .get(remaining)
            .and_then(|m| m.get(currency))
            .cloned()
            .unwrap_or_default();

        let one = BigRational::one();
        for (bound, edge) in options {
            let possible = rate * &bound;
            if possible <= one {
                break;
            }
            if self.best.len() == self.limit {
                let (worst_rank, worst_res) = &self.best[self.limit - 1];
                let worst_profit = worst_res.0 - worst_res.1;
                let max_profit_est = (BigRational::from_integer(BigInt::from(upper))
                    * (&possible - &one))
                    .min(
                        BigRational::from_integer(BigInt::from(balance)) * &bound
                            - BigRational::from_integer(BigInt::from(self.minimum)),
                    );

                let prune = match (self.sort_mode, worst_rank) {
                    (
                        SortMode::Gold,
                        RankKey::GoldKnown {
                            neg_profit_per_gold,
                            ..
                        },
                    ) => {
                        let min_gold = ((self.minimum + 1)
                            .saturating_mul(*self.gold_fees.get(self.base).unwrap_or(&0)))
                        .max(1);
                        (&max_profit_est / BigRational::from_integer(BigInt::from(min_gold)))
                            < -neg_profit_per_gold
                    }
                    (SortMode::Optimal, RankKey::Optimal { neg_score, .. }) => {
                        max_profit_est < -neg_score
                    }
                    (SortMode::Margin, _) => {
                        possible
                            < &one
                                + BigRational::new(
                                    BigInt::from(worst_profit),
                                    BigInt::from(worst_res.1),
                                )
                    }
                    (SortMode::Profit, _) => {
                        max_profit_est < BigRational::from_integer(BigInt::from(worst_profit))
                    }
                    _ => false,
                };
                if prune {
                    break;
                }
            }

            if *self.distance.get(&edge.get).unwrap_or(&self.max_steps) > remaining {
                continue;
            }
            if edge.get != self.base && visited.contains(&edge.get) {
                continue;
            }

            route.push(edge.clone());
            let mut next_upper = upper;
            let mut quote_res = self.quote(route, upper);
            if quote_res.is_none() {
                let mut low = self.minimum;
                let mut high = upper - 1;
                while low <= high {
                    let middle = (low + high) / 2;
                    if self.quote(route, middle).is_none() {
                        high = middle - 1;
                    } else {
                        low = middle + 1;
                    }
                }
                if high < self.minimum {
                    route.pop();
                    continue;
                }
                next_upper = high;
                quote_res = self.quote(route, next_upper);
            }

            if let Some((received, _)) = quote_res {
                if received > 0 {
                    let ratio = rate * &edge.rate;
                    if edge.get == self.base {
                        if let Some(candidate) = self.best_quote(route, next_upper, &ratio) {
                            self.best.push(candidate);
                            self.best.sort_by(|a, b| a.0.cmp(&b.0));
                            self.best.truncate(self.limit);
                        }
                    } else {
                        visited.insert(edge.get.clone());
                        self.walk(&edge.get, received, visited, route, &ratio, next_upper);
                        visited.remove(&edge.get);
                    }
                }
            }

            route.pop();
        }
    }
}

pub fn ranked_routes(
    edges: &[Rate],
    base: &str,
    capital: i64,
    max_steps: usize,
    limit: usize,
    sort_mode: SortMode,
    gold_budget: Option<i64>,
    gold_fees: &HashMap<String, i64>,
    capital_variation: i64,
    history: Option<&HashMap<i64, HashMap<(String, String), Rate>>>,
) -> Vec<RouteResult> {
    if capital <= 0 || max_steps < 2 || limit == 0 {
        return Vec::new();
    }
    let minimum = ((capital * (100 - capital_variation) + 99) / 100).max(1);
    let maximum = (capital * (100 + capital_variation) / 100).max(minimum);

    let mut graph: HashMap<String, Vec<Rate>> = HashMap::new();
    let mut reverse: HashMap<String, Vec<String>> = HashMap::new();
    for edge in edges {
        graph.entry(edge.give.clone()).or_default().push(edge.clone());
        reverse
            .entry(edge.get.clone())
            .or_default()
            .push(edge.give.clone());
    }

    let mut distance: HashMap<String, usize> = HashMap::new();
    distance.insert(base.to_string(), 0);
    let mut queue = VecDeque::new();
    queue.push_back(base.to_string());
    while let Some(currency) = queue.pop_front() {
        let depth = distance[&currency];
        if depth + 1 >= max_steps {
            continue;
        }
        if let Some(prevs) = reverse.get(&currency) {
            for prev in prevs {
                if !distance.contains_key(prev) {
                    distance.insert(prev.clone(), depth + 1);
                    queue.push_back(prev.clone());
                }
            }
        }
    }

    let mut return_bounds: Vec<HashMap<String, BigRational>> = Vec::with_capacity(max_steps);
    let mut base_map = HashMap::new();
    base_map.insert(base.to_string(), BigRational::one());
    return_bounds.push(base_map);

    for _ in 0..(max_steps - 1) {
        let prev = return_bounds.last().unwrap();
        let mut current = HashMap::new();
        current.insert(base.to_string(), BigRational::one());
        for outgoing_edges in graph.values() {
            for edge in outgoing_edges {
                if edge.give != base {
                    if let Some(prev_bound) = prev.get(&edge.get) {
                        let value = &edge.rate * prev_bound;
                        if current.get(&edge.give).is_none_or(|cur| value > *cur) {
                            current.insert(edge.give.clone(), value);
                        }
                    }
                }
            }
        }
        return_bounds.push(current);
    }

    let mut outgoing_cache = Vec::with_capacity(max_steps);
    for remaining in 0..max_steps {
        let bounds = &return_bounds[remaining];
        let mut by_currency = HashMap::new();
        for (currency, edges_list) in &graph {
            let mut opts: Vec<(BigRational, Rate)> = edges_list
                .iter()
                .filter_map(|edge| {
                    bounds
                        .get(&edge.get)
                        .map(|b| (&edge.rate * b, edge.clone()))
                })
                .collect();
            opts.sort_by(|a, b| b.0.cmp(&a.0));
            by_currency.insert(currency.clone(), opts);
        }
        outgoing_cache.push(by_currency);
    }

    let mut solver = Solver {
        base,
        max_steps,
        limit,
        sort_mode,
        gold_budget,
        gold_fees,
        history,
        minimum,
        distance,
        outgoing_cache,
        stability_cache: HashMap::new(),
        best: Vec::new(),
    };

    let mut visited = HashSet::new();
    visited.insert(base.to_string());
    let mut route = Vec::with_capacity(max_steps);
    let one = BigRational::one();
    solver.walk(base, maximum, &mut visited, &mut route, &one, maximum);

    solver.best.into_iter().map(|(_, res)| res).collect()
}

pub fn save_flip_blacklist(
    conn: &Connection,
    league: &str,
    blacklist: &[String],
) -> Result<(), CoreError> {
    let key = format!("flip_blacklist:{league}");
    let json = serde_json::to_string(blacklist)?;
    save_preference(conn, &key, &json)
}

pub fn load_flip_blacklist(conn: &Connection, league: &str) -> Result<Vec<String>, CoreError> {
    let key = format!("flip_blacklist:{league}");
    let raw = get_preference(conn, &key, "[]")?;
    let parsed = serde_json::from_str::<Vec<String>>(&raw).unwrap_or_default();
    Ok(parsed)
}

const FLIP_FAVORITES_KEY: &str = "flip_currency_favorites";

pub fn load_flip_favorites(conn: &Connection) -> Result<Vec<String>, CoreError> {
    let raw = get_preference(conn, FLIP_FAVORITES_KEY, "[]")?;
    Ok(serde_json::from_str(&raw).unwrap_or_default())
}

pub fn set_flip_favorite(
    conn: &mut Connection, currency: &str, favorite: bool,
) -> Result<Vec<String>, CoreError> {
    let tx = conn.transaction_with_behavior(TransactionBehavior::Immediate)?;
    let mut favorites = load_flip_favorites(&tx)?;
    favorites.retain(|id| id != currency);
    if favorite {
        favorites.push(currency.to_owned());
    }
    save_preference(&tx, FLIP_FAVORITES_KEY, &serde_json::to_string(&favorites)?)?;
    tx.commit()?;
    Ok(favorites)
}

const RISK_LABELS: [&str; 4] = [
    "Низкий риск",
    "Умеренный риск",
    "Средний риск",
    "Высокий риск",
];

fn market_rows(conn: &Connection, league: &str, cutoff: i64, boundary: i64) -> Result<Vec<MarketRow>, CoreError> {
    let mut stmt = conn.prepare(
        "SELECT item, unit, seen, raw FROM stats
         WHERE league = ?1 AND source = 'GGG' AND seen >= ?2 AND seen < ?3",
    )?;
    let rows = stmt.query_map(params![league, cutoff, boundary], |row| {
        Ok(MarketRow { item: row.get(0)?, unit: row.get(1)?, seen: row.get(2)?, raw: row.get(3)? })
    })?;
    Ok(rows.collect::<Result<Vec<_>, _>>()?)
}

fn latest_flip_hour(conn: &Connection, league: &str, boundary: i64) -> Result<Option<i64>, CoreError> {
    Ok(conn.query_row(
        "SELECT MAX(seen) FROM stats WHERE league = ?1 AND source = 'GGG' AND seen < ?2",
        params![league, boundary],
        |row| row.get(0),
    )?)
}

#[derive(Serialize)]
pub struct RouteReplay {
    pub price_hour: Option<i64>,
    pub quotes: Vec<(i64, i64)>,
    pub failure: Option<&'static str>,
}

pub fn latest_route_replay(
    conn: &Connection, league: &str, pairs: &[(String, String)], amount: i64,
) -> Result<RouteReplay, CoreError> {
    let boundary = chrono::Utc::now().timestamp().div_euclid(3600) * 3600;
    replay_at(conn, league, pairs, amount, boundary)
}

fn replay_at(
    conn: &Connection, league: &str, pairs: &[(String, String)], amount: i64, boundary: i64,
) -> Result<RouteReplay, CoreError> {
    let price_hour = latest_flip_hour(conn, league, boundary)?;
    let Some(hour) = price_hour else {
        return Ok(RouteReplay { price_hour, quotes: Vec::new(), failure: Some("missing") });
    };
    let markets = market_rows(conn, league, hour - 3600, hour + 3600)?;
    let rates = route_market_history(&markets, hour + 3600, 1)
        .remove(&hour)
        .unwrap_or_default();
    let (steps, failure) = replay_pairs(
        pairs.iter().map(|(give, get)| (give.as_str(), get.as_str())),
        amount, &rates, None, gold_fees_map(),
    );
    Ok(RouteReplay { price_hour, quotes: steps.into_iter().map(|(_, paid, received)| (paid, received)).collect(), failure })
}

pub fn compute_flips(conn: &Connection, req: &FlipRequest) -> Result<FlipResponse, CoreError> {
    let boundary = (now_epoch() / 3600) * 3600;
    compute_flips_at(conn, req, boundary)
}

pub fn compute_flips_at(
    conn: &Connection,
    req: &FlipRequest,
    boundary: i64,
) -> Result<FlipResponse, CoreError> {
    let Some(price_hour) = latest_flip_hour(conn, &req.league, boundary)? else {
        return Ok(FlipResponse {
            league: req.league.clone(),
            boundary,
            price_hour: None,
            has_market_data: false,
            currencies: Vec::new(),
            base: req.base.clone().unwrap_or_else(|| EXALTED_ORB.to_string()),
            blacklist: Vec::new(),
            routes: Vec::new(),
            recipes: Vec::new(),
        });
    };
    let snapshot_end = price_hour + 3600;
    let history_hours = ROUTE_CHECK_HOURS + 2;
    let cutoff = snapshot_end - history_hours * 3600;
    let markets = market_rows(conn, &req.league, cutoff, snapshot_end)?;
    let history = route_market_history(&markets, snapshot_end, ROUTE_CHECK_HOURS + 1);
    let check_history = history.iter()
        .filter(|(hour, _)| **hour != price_hour)
        .map(|(hour, rates)| (*hour, rates.clone()))
        .collect();

    let market_items: HashSet<String> = markets
        .iter()
        .filter(|m| m.seen >= snapshot_end - 7200)
        .flat_map(|m| [m.item.clone(), m.unit.clone()])
        .collect();

    let mut currencies: Vec<CurrencyOption> = market_items
        .iter()
        .map(|id| CurrencyOption {
            id: id.clone(),
            name: currency_name(id),
            icon: currency_icon(id),
        })
        .collect();
    currencies.sort_by(|a, b| {
        a.name
            .to_lowercase()
            .cmp(&b.name.to_lowercase())
            .then_with(|| a.id.cmp(&b.id))
    });

    let base = match &req.base {
        Some(b) if market_items.contains(b) => b.clone(),
        _ => currencies
            .iter()
            .find(|c| c.id == EXALTED_ORB)
            .or_else(|| currencies.first())
            .map(|c| c.id.clone())
            .unwrap_or_else(|| EXALTED_ORB.to_string()),
    };

    let raw_blacklist = match &req.blacklist {
        Some(list) => list.clone(),
        None => load_flip_blacklist(conn, &req.league)?,
    };
    let blacklist: Vec<String> = raw_blacklist
        .into_iter()
        .filter(|id| id != &base && market_items.contains(id))
        .collect();
    let excluded: HashSet<&str> = blacklist.iter().map(String::as_str).collect();

    let edges: Vec<Rate> = history
        .get(&price_hour)
        .map(|m| {
            m.values()
                .filter(|edge| {
                    edge.max_input.is_some_and(|v| v > 0)
                        && !excluded.contains(edge.give.as_str())
                        && !excluded.contains(edge.get.as_str())
                })
                .cloned()
                .collect()
        })
        .unwrap_or_default();

    let gold_fees = gold_fees_map();
    let max_steps = req.max_steps.clamp(2, 5);
    let capital = req.capital.max(1);
    let history_ref = if req.sort_mode == SortMode::Optimal {
        Some(&check_history)
    } else {
        None
    };

    let ranked = ranked_routes(
        &edges,
        &base,
        capital,
        max_steps,
        DEFAULT_ROUTE_LIMIT,
        req.sort_mode,
        req.gold_budget,
        gold_fees,
        CAPITAL_VARIATION,
        history_ref,
    );

    let base_name = currency_name(&base);
    let routes: Vec<FlipRouteDto> = ranked
        .into_iter()
        .enumerate()
        .map(|(index, (final_amount, spent, steps))| {
            let profit = final_amount - spent;
            let margin_pct = if spent > 0 {
                (profit as f64 / spent as f64) * 100.0
            } else {
                0.0
            };
            let risk_level = route_risk_level(&steps);
            let risk_label = RISK_LABELS
                .get(risk_level)
                .copied()
                .unwrap_or("Высокий риск")
                .to_string();

            let path_refs: Vec<&Rate> = steps.iter().map(|(e, _, _)| e).collect();
            let (stability_profitable, stability_checked) =
                route_stability(&path_refs, spent, &check_history, req.gold_budget, gold_fees);
            let est_minutes = route_minutes(&steps);
            let profit_per_hour = est_minutes
                .filter(|m| *m > 0.0)
                .map(|m| profit as f64 * 60.0 / m.max(1.0));

            let costs = step_gold_costs(&steps, gold_fees);
            let known_gold: Vec<i64> = costs.iter().flatten().copied().collect();
            let total_gold = if known_gold.is_empty() {
                None
            } else {
                Some(known_gold.iter().sum())
            };
            let gold_partial = !known_gold.is_empty() && known_gold.len() < costs.len();
            let profit_per_10k_gold = if known_gold.len() == costs.len() {
                total_gold
                    .filter(|&g| g > 0)
                    .map(|g| (profit as f64 * 10_000.0) / g as f64)
            } else {
                None
            };

            let (be_index, _, be_received) = break_even_step(&steps);
            let step_dtos: Vec<FlipStepDto> = steps
                .into_iter()
                .enumerate()
                .map(|(step_idx, (edge, paid, received))| {
                    let rate_f64 = edge.rate.to_f64().unwrap_or(0.0);
                    let est = step_minutes(&edge, paid);
                    let price_change_pct = edge
                        .price_change
                        .as_ref()
                        .and_then(|c| c.to_f64())
                        .map(|v| v * 100.0);
                    FlipStepDto {
                        give_name: currency_name(&edge.give),
                        give_icon: currency_icon(&edge.give),
                        give_id: edge.give,
                        get_name: currency_name(&edge.get),
                        get_icon: currency_icon(&edge.get),
                        get_id: edge.get,
                        paid,
                        received,
                        rate: rate_f64,
                        hourly_volume: edge.hourly_volume,
                        price_change_pct,
                        gold_cost: costs[step_idx],
                        break_even_received: (step_idx == be_index).then_some(be_received),
                        est_minutes: est,
                    }
                })
                .collect();

            FlipRouteDto {
                index,
                spent,
                final_amount,
                profit,
                margin_pct,
                base_id: base.clone(),
                base_name: base_name.clone(),
                total_gold,
                gold_partial,
                risk_level,
                risk_label,
                stability_profitable,
                stability_checked,
                profit_per_10k_gold,
                est_minutes,
                profit_per_hour,
                steps: step_dtos,
            }
        })
        .collect();

    let recipes = crate::recipes::compute_recipes(
        &base,
        history.get(&price_hour).unwrap_or(&HashMap::new()),
        &check_history,
        gold_fees,
    );

    Ok(FlipResponse {
        league: req.league.clone(),
        boundary,
        price_hour: Some(price_hour),
        has_market_data: true,
        currencies,
        base,
        blacklist,
        routes,
        recipes,
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::currency::DIVINE_ORB;
    use crate::storage::open_in_memory;
    use serde_json::json;

    const CHAOS_ORB: &str = "Metadata/Items/Currency/CurrencyRerollRare";

    #[test]
    fn saves_and_removes_flip_favorites_independently_of_market_favorites() {
        let mut conn = open_in_memory().unwrap();
        let market_key = crate::market::FAVORITES_KEY;
        save_preference(&conn, market_key, r#"["market-item"]"#).unwrap();
        assert!(load_flip_favorites(&conn).unwrap().is_empty());
        set_flip_favorite(&mut conn, EXALTED_ORB, true).unwrap();
        set_flip_favorite(&mut conn, EXALTED_ORB, true).unwrap();
        set_flip_favorite(&mut conn, DIVINE_ORB, true).unwrap();
        assert_eq!(load_flip_favorites(&conn).unwrap(), [EXALTED_ORB, DIVINE_ORB]);
        assert_eq!(set_flip_favorite(&mut conn, EXALTED_ORB, false).unwrap(), [DIVINE_ORB]);
        assert_eq!(get_preference(&conn, market_key, "[]").unwrap(), r#"["market-item"]"#);
    }

    fn insert_pair(
        conn: &Connection,
        league: &str,
        seen: i64,
        a: &str,
        b: &str,
        vol_a: i64,
        vol_b: i64,
    ) {
        let raw = json!({
            "league": league,
            "market_pair": [a, b],
            "volume_traded": {
                a: vol_a,
                b: vol_b,
            }
        })
        .to_string();
        conn.execute(
            "INSERT INTO stats (league, source, seen, category, item, unit, name, price, volume, raw)
             VALUES (?1, 'GGG', ?2, 'Часовой дайджест', ?3, ?4, ?3, ?5, ?6, ?7)",
            params![
                league,
                seen,
                a,
                b,
                vol_b as f64 / vol_a as f64,
                vol_a as f64,
                raw
            ],
        )
        .unwrap();
    }

    #[test]
    fn finds_profitable_three_step_cycle_and_respects_filters() {
        let conn = open_in_memory().unwrap();
        let boundary = 1_700_003_600_i64;
        let hour = boundary - 3600;

        // Profitable cycle: Exalted -> Chaos -> Divine -> Exalted
        // 1000 Exalted -> 1000 Chaos (1:1)
        // 1000 Chaos -> 100 Divine (10:1)
        // 100 Divine -> 1300 Exalted (1:13)
        // Even with 0.97 safety factor per leg: 0.97^3 * 1.3 ≈ 1.186 -> +18.6% profit!
        insert_pair(&conn, "Standard", hour, EXALTED_ORB, CHAOS_ORB, 1000, 1000);
        insert_pair(&conn, "Standard", hour, CHAOS_ORB, DIVINE_ORB, 1000, 100);
        insert_pair(&conn, "Standard", hour, DIVINE_ORB, EXALTED_ORB, 100, 1300);

        let res = compute_flips_at(
            &conn,
            &FlipRequest {
                league: "Standard".to_string(),
                capital: 100,
                base: Some(EXALTED_ORB.to_string()),
                max_steps: 5,
                sort_mode: SortMode::Optimal,
                gold_budget: None,
                blacklist: None,
            },
            boundary,
        )
        .unwrap();

        assert!(res.has_market_data);
        assert!(!res.routes.is_empty());
        let top = &res.routes[0];
        assert_eq!(top.steps.len(), 3);
        assert!(top.profit > 0);
        assert!(top.total_gold.is_some());

        // Blacklisting Chaos breaks the cycle
        let blocked = compute_flips_at(
            &conn,
            &FlipRequest {
                league: "Standard".to_string(),
                capital: 100,
                base: Some(EXALTED_ORB.to_string()),
                max_steps: 5,
                sort_mode: SortMode::Profit,
                gold_budget: None,
                blacklist: Some(vec![CHAOS_ORB.to_string()]),
            },
            boundary,
        )
        .unwrap();
        assert!(blocked.routes.is_empty());

        // Tight gold budget filters out the route
        let gold_limited = compute_flips_at(
            &conn,
            &FlipRequest {
                league: "Standard".to_string(),
                capital: 100,
                base: Some(EXALTED_ORB.to_string()),
                max_steps: 5,
                sort_mode: SortMode::Gold,
                gold_budget: Some(10),
                blacklist: Some(vec![]),
            },
            boundary,
        )
        .unwrap();
        assert!(gold_limited.routes.is_empty());
    }

    #[test]
    fn uses_most_recent_completed_hour_with_exchanges_in_this_league() {
        let conn = open_in_memory().unwrap();
        let boundary = 1_700_002_800;
        let last_hour = boundary - 3600;
        let older_hour = boundary - 6 * 3600;
        insert_pair(&conn, "Standard", older_hour, EXALTED_ORB, CHAOS_ORB, 1000, 1000);
        insert_pair(&conn, "Standard", older_hour, CHAOS_ORB, DIVINE_ORB, 1000, 100);
        insert_pair(&conn, "Standard", older_hour, DIVINE_ORB, EXALTED_ORB, 100, 1300);
        insert_pair(&conn, "Hardcore", last_hour, EXALTED_ORB, CHAOS_ORB, 1000, 1000);
        insert_pair(&conn, "Standard", boundary, EXALTED_ORB, DIVINE_ORB, 1000, 100);
        let request = FlipRequest {
            league: "Standard".into(),
            capital: 100,
            base: Some(EXALTED_ORB.into()),
            max_steps: 5,
            sort_mode: SortMode::Optimal,
            gold_budget: None,
            blacklist: None,
        };
        let pairs = [(EXALTED_ORB.into(), CHAOS_ORB.into())];
        let fallback = compute_flips_at(&conn, &request, boundary).unwrap();
        assert_eq!(fallback.price_hour, Some(older_hour));
        assert!(!fallback.routes.is_empty());
        let replay = replay_at(&conn, "Standard", &pairs, 100, boundary).unwrap();
        assert_eq!(replay.price_hour, Some(older_hour));
        assert_eq!(replay.quotes, [(100, 97)]);

        insert_pair(&conn, "Standard", last_hour, EXALTED_ORB, DIVINE_ORB, 1000, 100);
        let fresh = compute_flips_at(&conn, &request, boundary).unwrap();
        assert_eq!(fresh.price_hour, Some(last_hour));
        assert!(fresh.routes.is_empty());
        let replay = replay_at(&conn, "Standard", &pairs, 100, boundary).unwrap();
        assert_eq!(replay.price_hour, Some(last_hour));
        assert_eq!(replay.failure, Some("missing"));
    }

    #[test]
    fn evaluates_simulacrum_recipe() {
        let conn = open_in_memory().unwrap();
        let boundary = 1_700_003_600_i64;
        let shard = "Metadata/Items/Currency/CurrencyAfflictionShard";
        let sim = "Metadata/Items/MapFragments/CurrencyAfflictionFragment";
        for h in 1..=3 {
            // 1 Exalted = 10 осколков; Симулякр = 50 Exalted → 300 осколков стоят 30, продаём за ~50.
            insert_pair(&conn, "Standard", boundary - 3600 * h, EXALTED_ORB, shard, 10_000, 100_000);
            insert_pair(&conn, "Standard", boundary - 3600 * h, sim, EXALTED_ORB, 100, 5_000);
        }
        let res = compute_flips_at(
            &conn,
            &FlipRequest {
                league: "Standard".to_string(),
                capital: 100,
                base: Some(EXALTED_ORB.to_string()),
                max_steps: 3,
                sort_mode: SortMode::Profit,
                gold_budget: None,
                blacklist: Some(vec![]),
            },
            boundary,
        )
        .unwrap();
        let r = res.recipes.iter().find(|r| r.id == "simulacrum").unwrap();
        assert!(r.available);
        assert!(r.profit.unwrap() > 15.0, "{r:?}");
        assert!(r.stability_checked >= 1);
        let core = res.recipes.iter().find(|r| r.id == "origin_core").unwrap();
        assert!(!core.available);
    }
}
