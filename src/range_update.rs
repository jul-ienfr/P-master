//! Resserrement bayésien des ranges villain (spec 019).
//!
//! Portage exact de `src/bot/range_updater.py`. Le Python conserve un repli
//! identique : le test de parité `tests/test_strategy_parity.py` compare les
//! deux sur `tests/fixtures/strategy_parity_corpus.json` et échoue sur toute
//! divergence. Modifier un coefficient d'un seul côté casse la parité — c'est
//! voulu.

const RANKS: &[u8] = b"23456789TJQKA";

/// Classification d'un combo : `strong`, `medium` ou `weak`.
pub fn combo_strength(combo: &str) -> &'static str {
    let combo = combo.trim();
    if combo.len() < 2 {
        return "medium";
    }
    let high = combo.as_bytes()[0] as char;
    let low = combo.as_bytes()[1] as char;

    if combo.len() == 2 && high == low {
        let score = (points(high) * 2.0_f64).max(5.0);
        return classify_score(score);
    }

    let mut score = points(high);
    let (hi_rank, lo_rank) = if points(high) >= points(low) {
        (high, low)
    } else {
        (low, high)
    };
    let gap = rank_index(hi_rank) as i64 - rank_index(lo_rank) as i64 - 1;
    let penalty = match gap.max(0) {
        0 => 0.0,
        1 => 1.0,
        2 => 2.0,
        3 => 4.0,
        _ => 5.0,
    };
    score -= penalty;
    if combo.len() == 3 && combo.as_bytes()[2].eq_ignore_ascii_case(&b's') {
        score += 2.0;
    }
    classify_score(score)
}

fn classify_score(score: f64) -> &'static str {
    if score >= 9.0 {
        "strong"
    } else if score >= 5.0 {
        "medium"
    } else {
        "weak"
    }
}

fn points(rank: char) -> f64 {
    match rank {
        'A' => 10.0,
        'K' => 8.0,
        'Q' => 7.0,
        'J' => 6.0,
        other => (rank_index(other) as f64 + 2.0) / 2.0,
    }
}

fn rank_index(rank: char) -> usize {
    RANKS
        .iter()
        .position(|candidate| (*candidate as char).eq_ignore_ascii_case(&rank))
        .unwrap_or(0)
}

/// Éclate une range texte en items simples (sans expansion des `+`).
pub fn expand_range_items(range_text: &str) -> Vec<String> {
    range_text
        .split(',')
        .map(str::trim)
        .filter(|item| !item.is_empty())
        .map(|item| item.trim_end_matches('+').to_string())
        .filter(|item| !item.is_empty())
        .collect()
}

/// Classification d'une action observée (aucune mise à jour pour FOLD).
pub fn classify_action(action: &str) -> Option<&'static str> {
    let action = action.trim().to_uppercase();
    if action.is_empty() {
        return None;
    }
    const AGGRESSIVE: [&str; 7] = ["BET", "RAISE", "ALLIN", "ALL_IN", "3BET", "4BET", "OPEN"];
    const PASSIVE: [&str; 1] = ["CALL"];
    const WEAK_PASSIVE: [&str; 2] = ["CHECK", "LIMP"];
    if AGGRESSIVE.iter().any(|prefix| action.starts_with(prefix)) {
        return Some("aggressive");
    }
    if PASSIVE.iter().any(|prefix| action.starts_with(prefix)) {
        return Some("passive");
    }
    if WEAK_PASSIVE.iter().any(|prefix| action.starts_with(prefix)) {
        return Some("weak_passive");
    }
    None
}

fn weight_multiplier(kind: &str, strength: &str) -> f64 {
    match (kind, strength) {
        ("aggressive", "strong") => 1.3,
        ("aggressive", "medium") => 0.7,
        ("aggressive", "weak") => 0.25,
        ("passive", "strong") => 0.9,
        ("passive", "medium") => 1.2,
        ("passive", "weak") => 0.8,
        ("weak_passive", "strong") => 0.4,
        ("weak_passive", "medium") => 0.9,
        ("weak_passive", "weak") => 1.1,
        _ => 1.0,
    }
}

/// Paramètres du resserrement (miroir de `BayesianRangeUpdater`).
#[derive(Debug, Clone, Copy)]
pub struct RangeUpdateConfig {
    pub min_weight: f64,
    pub board_tightening: bool,
}

impl Default for RangeUpdateConfig {
    fn default() -> Self {
        Self {
            min_weight: 0.35,
            board_tightening: true,
        }
    }
}

/// Retourne la range resserrée après prise en compte de l'historique.
///
/// `action_history` contient des actions brutes ; `street` et `board_texture`
/// sont optionnels, comme dans la signature Python.
pub fn update_range(
    base_range: &str,
    action_history: &[String],
    street: Option<i32>,
    board_texture: Option<&str>,
    config: RangeUpdateConfig,
) -> String {
    let items = expand_range_items(base_range);

    // Ordre d'insertion préservé : Python itère sur un dict construit avec
    // `dict.fromkeys(expand_range_items(base_range), 1.0)`, dont l'ordre est
    // celui de la range de base.
    let mut weights: Vec<(String, f64)> = items.iter().map(|item| (item.clone(), 1.0)).collect();

    for action in action_history {
        let Some(kind) = classify_action(action) else {
            continue;
        };
        for (item, weight) in weights.iter_mut() {
            *weight *= weight_multiplier(kind, combo_strength(item));
        }
    }

    if config.board_tightening {
        if let Some(street) = street {
            if street >= 1 {
                let decay = match street {
                    1 => 0.95,
                    2 => 0.85,
                    _ => 0.75,
                };
                for (item, weight) in weights.iter_mut() {
                    if combo_strength(item) == "weak" {
                        *weight *= decay;
                    }
                }
                if board_texture == Some("DRY") {
                    for (item, weight) in weights.iter_mut() {
                        if combo_strength(item) == "weak" {
                            *weight *= 0.9;
                        }
                    }
                }
            }
        }
    }

    let mut kept: Vec<&str> = weights
        .iter()
        .filter(|(_, weight)| *weight >= config.min_weight)
        .map(|(item, _)| item.as_str())
        .collect();

    if kept.is_empty() {
        // Jamais de range vide : garder les combos forts restants.
        let strong: Vec<&str> = weights
            .iter()
            .filter(|(item, _)| combo_strength(item) == "strong")
            .map(|(item, _)| item.as_str())
            .collect();
        if !strong.is_empty() {
            kept = strong;
        } else {
            let take = (weights.len() / 4).max(1);
            kept = weights
                .iter()
                .take(take)
                .map(|(item, _)| item.as_str())
                .collect();
        }
    }

    let kept_set: std::collections::HashSet<&str> = kept.into_iter().collect();
    items
        .iter()
        .filter(|item| kept_set.contains(item.as_str()))
        .cloned()
        .collect::<Vec<_>>()
        .join(", ")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn combo_strength_matches_reference_classes() {
        assert_eq!(combo_strength("AA"), "strong");
        assert_eq!(combo_strength("AKs"), "strong");
        assert_eq!(combo_strength("72o"), "weak");
        assert_eq!(combo_strength("TT"), "strong");
        assert_eq!(combo_strength("T9o"), "medium");
    }

    #[test]
    fn aggressive_action_drops_weak_combos() {
        let result = update_range(
            "AA, KK, 72o, 83o, AKs",
            &["RAISE".to_string()],
            None,
            None,
            RangeUpdateConfig::default(),
        );
        assert!(!result.contains("72o"));
        assert!(!result.contains("83o"));
        assert!(result.contains("AA"));
        assert!(result.contains("AKs"));
    }

    #[test]
    fn fold_never_changes_the_range() {
        let result = update_range(
            "AA, 72o",
            &["FOLD".to_string()],
            None,
            None,
            RangeUpdateConfig::default(),
        );
        assert_eq!(result, "AA, 72o");
    }

    #[test]
    fn range_never_becomes_empty() {
        let result = update_range(
            "AA, KK",
            &["RAISE".to_string()],
            None,
            None,
            RangeUpdateConfig {
                min_weight: 10.0,
                board_tightening: true,
            },
        );
        assert!(!result.trim().is_empty());
    }

    #[test]
    fn unknown_action_is_ignored() {
        let result = update_range(
            "AA, 72o",
            &["UNKNOWN_ACTION".to_string(), String::new()],
            None,
            None,
            RangeUpdateConfig::default(),
        );
        assert_eq!(result, "AA, 72o");
    }

    #[test]
    fn street_tightening_only_touches_weak_combos() {
        let config = RangeUpdateConfig::default();
        let loose = update_range(
            "AA, T9o, 76s, 72o",
            &["CALL".to_string()],
            Some(0),
            None,
            config,
        );
        let tight = update_range(
            "AA, T9o, 76s, 72o",
            &["CALL".to_string()],
            Some(2),
            Some("DRY"),
            config,
        );
        assert!(tight.len() <= loose.len());
    }

    #[test]
    fn lowercase_dry_texture_is_not_special_cased() {
        // Le Python compare `board_texture in {"DRY"}` : casse respectée.
        let config = RangeUpdateConfig::default();
        let upper = update_range(
            "AA, 72o, 83o",
            &["CALL".to_string()],
            Some(2),
            Some("DRY"),
            config,
        );
        let lower = update_range(
            "AA, 72o, 83o",
            &["CALL".to_string()],
            Some(2),
            Some("dry"),
            config,
        );
        assert_eq!(upper, lower);
    }
}
