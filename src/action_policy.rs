//! Politique d'action : normalisation d'une action solveur et sélection
//! GTO / exploitation / RL (spec 019).
//!
//! Portage exact de `DecisionMaker._normalize_solver_action`,
//! `_normalize_runtime_actions` et `_select_exploit_action`. Le Python conserve
//! un repli identique ; `tests/test_strategy_parity.py` compare les deux sur
//! `tests/fixtures/strategy_parity_corpus.json`.

/// Normalise un nom d'action : trim + majuscules ; vide → `None`.
pub fn normalize_action_name(action: Option<&str>) -> Option<String> {
    let action = action?;
    let trimmed = action.trim();
    if trimmed.is_empty() {
        return None;
    }
    Some(trimmed.to_uppercase())
}

/// Normalise une liste d'actions légales (même regroupement que le Python).
pub fn normalize_runtime_actions(legal_actions: &[String]) -> Vec<String> {
    let mut normalized: Vec<String> = Vec::new();
    for action in legal_actions {
        let Some(raw) = normalize_action_name(Some(action)) else {
            continue;
        };
        let mapped = if raw.starts_with("BET") {
            "BET".to_string()
        } else if raw.starts_with("RAISE") {
            "RAISE".to_string()
        } else if raw.starts_with("ALLIN") || raw.starts_with("ALL_IN") {
            "ALL_IN".to_string()
        } else {
            raw
        };
        // `dict.fromkeys` : dédoublonnage en préservant l'ordre.
        if !normalized.contains(&mapped) {
            normalized.push(mapped);
        }
    }
    normalized
}

/// Ramène une action du solveur à une action légale du runtime.
///
/// Règle absolue : une variante d'all-in n'est **jamais** traduite en FOLD.
pub fn normalize_solver_action(action_name: Option<&str>, legal_actions: &[String]) -> String {
    let normalized = normalize_action_name(action_name);
    let normalized_legal = normalize_runtime_actions(legal_actions);

    if let Some(name) = normalized.as_deref() {
        if (name.starts_with("ALLIN") || name.starts_with("ALL_IN"))
            && normalized_legal
                .iter()
                .any(|value| value == "ALL_IN" || value == "ALLIN")
        {
            return "ALL_IN".to_string();
        }
    }

    if let Some(name) = normalized.as_deref() {
        if normalized_legal.iter().any(|value| value == name) {
            return name.to_string();
        }
        if name.starts_with("BET") && normalized_legal.iter().any(|value| value == "BET") {
            return "BET".to_string();
        }
        if name.starts_with("RAISE") && normalized_legal.iter().any(|value| value == "RAISE") {
            return "RAISE".to_string();
        }
        if name == "CHECK"
            && normalized_legal.iter().any(|value| value == "CALL")
            && !normalized_legal.iter().any(|value| value == "CHECK")
        {
            return "CALL".to_string();
        }
        if name == "CALL"
            && normalized_legal.iter().any(|value| value == "CHECK")
            && !normalized_legal.iter().any(|value| value == "CALL")
        {
            return "CHECK".to_string();
        }
    }

    if normalized_legal.iter().any(|value| value == "FOLD") {
        return "FOLD".to_string();
    }
    normalized_legal
        .first()
        .cloned()
        .unwrap_or_else(|| "CHECK".to_string())
}

/// Seuil de déviation : en dessous, on reste strictement GTO.
pub const MIN_DEVIATION_CAP: f64 = 0.08;

/// Profil structuré villain (sous-ensemble utilisé par la sélection).
#[derive(Debug, Clone, Copy, Default)]
pub struct ExploitProfile {
    pub deviation_cap: f64,
    pub exploit_confidence: f64,
}

impl ExploitProfile {
    /// Lit les deux champs avec la même coercition que le Python
    /// (`float(profile.get(x, 0.0) or 0.0)`).
    pub fn from_values(deviation_cap: Option<f64>, exploit_confidence: Option<f64>) -> Self {
        Self {
            deviation_cap: deviation_cap.unwrap_or(0.0),
            exploit_confidence: exploit_confidence.unwrap_or(0.0),
        }
    }
}

/// Résultat d'une sélection : action choisie et source.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ActionSelection {
    pub action: String,
    pub source: &'static str,
}

/// Sélection GTO / exploitation, sans override RL.
///
/// L'override RL est piloté par l'état du `DecisionMaker` (`rl_agent`,
/// `enable_validated_rl`) et n'est pas couvert ici : le Python le traite avant
/// d'appeler le natif. Le portage couvre la déviation EV, qui est le calcul.
///
/// Sémantique reproduite à l'identique, y compris ses deux subtilités :
///
/// - les clés de `ev_by_action` sont comparées **brutes** aux noms d'actions
///   légales normalisés (le Python fait `action in normalized_legal_actions`) ;
/// - `candidates.sort(reverse=True)` trie des tuples `(ev, action)` : à EV
///   égale, le départage se fait sur le nom d'action **décroissant**.
pub fn select_action(
    legal_actions: &[String],
    gto_action: &str,
    profile: ExploitProfile,
    ev_by_action: Option<&[(String, f64)]>,
) -> ActionSelection {
    // Le Python construit cette table avec `_normalize_action_name`, qui ne
    // regroupe PAS les variantes (`BET_50` reste `BET_50`) ; il restitue
    // ensuite le texte **d'origine** de la liste légale (`call`, pas `CALL`).
    let normalized_legal: Vec<(String, &String)> = legal_actions
        .iter()
        .filter_map(|action| normalize_action_name(Some(action)).map(|norm| (norm, action)))
        .collect();
    let gto_normalized = normalize_action_name(Some(gto_action)).unwrap_or_default();

    if profile.deviation_cap < MIN_DEVIATION_CAP {
        return ActionSelection {
            action: gto_action.to_string(),
            source: "GTO_RUST",
        };
    }

    if let Some(evs) = ev_by_action {
        // `ev_by_action.get(normalized_gto)` : recherche par nom normalisé.
        let gto_ev = evs
            .iter()
            .find(|(action, _)| action.as_str() == gto_normalized)
            .map(|(_, ev)| *ev);

        if let Some(gto_ev) = gto_ev {
            if !evs.is_empty() && profile.exploit_confidence >= 0.3 {
                let gain_threshold = profile.deviation_cap * 0.5;
                let mut candidates: Vec<(f64, String, String)> = Vec::new();
                for (action, ev) in evs {
                    // `action in normalized_legal_actions` : comparaison brute
                    // sur les clés d'EV, puis restitution du texte **d'origine**
                    // de la liste légale (le dict Python est normalisé→original).
                    let Some(original) = normalized_legal
                        .iter()
                        .find(|(norm, _)| norm == action)
                        .map(|(_, raw)| *raw)
                    else {
                        continue;
                    };
                    if action.as_str() == gto_normalized {
                        continue;
                    }
                    if *ev - gto_ev >= gain_threshold {
                        candidates.push((*ev, action.clone(), original.clone()));
                    }
                }
                if !candidates.is_empty() {
                    // Tri décroissant sur (ev, action), comme
                    // `candidates.sort(reverse=True)` sur des tuples Python.
                    candidates.sort_by(|left, right| {
                        right
                            .0
                            .partial_cmp(&left.0)
                            .unwrap_or(std::cmp::Ordering::Equal)
                            .then_with(|| right.1.cmp(&left.1))
                    });
                    return ActionSelection {
                        action: candidates[0].2.clone(),
                        source: "EXPLOIT_EV",
                    };
                }
            }
        }
    }

    ActionSelection {
        action: gto_action.to_string(),
        source: "GTO_RUST",
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn legal(values: &[&str]) -> Vec<String> {
        values.iter().map(|value| value.to_string()).collect()
    }

    #[test]
    fn allin_is_never_translated_to_fold() {
        let result = normalize_solver_action(Some("ALLIN_50"), &legal(&["FOLD", "CALL", "ALL_IN"]));
        assert_eq!(result, "ALL_IN");
    }

    #[test]
    fn bet_maps_onto_legal_bet() {
        let result = normalize_solver_action(Some("BET_50"), &legal(&["FOLD", "CALL", "BET"]));
        assert_eq!(result, "BET");
    }

    #[test]
    fn check_becomes_call_when_check_is_not_legal() {
        let result = normalize_solver_action(Some("CHECK"), &legal(&["FOLD", "CALL"]));
        assert_eq!(result, "CALL");
    }

    #[test]
    fn unknown_action_falls_back_to_fold() {
        let result = normalize_solver_action(Some("WHATEVER"), &legal(&["FOLD", "CALL"]));
        assert_eq!(result, "FOLD");
    }

    #[test]
    fn low_deviation_cap_stays_gto() {
        let selection = select_action(
            &legal(&["FOLD", "CALL", "RAISE"]),
            "CALL",
            ExploitProfile::from_values(Some(0.05), Some(0.9)),
            None,
        );
        assert_eq!(selection.source, "GTO_RUST");
        assert_eq!(selection.action, "CALL");
    }

    #[test]
    fn ev_gain_above_threshold_deviates() {
        let evs = vec![
            ("CALL".to_string(), 1.0_f64),
            ("RAISE".to_string(), 2.0_f64),
        ];
        let selection = select_action(
            &legal(&["FOLD", "CALL", "RAISE"]),
            "CALL",
            ExploitProfile::from_values(Some(0.4), Some(0.9)),
            Some(&evs),
        );
        assert_eq!(selection.source, "EXPLOIT_EV");
        assert_eq!(selection.action, "RAISE");
    }

    #[test]
    fn ev_gain_below_threshold_stays_gto() {
        let evs = vec![
            ("CALL".to_string(), 1.0_f64),
            ("RAISE".to_string(), 1.01_f64),
        ];
        let selection = select_action(
            &legal(&["FOLD", "CALL", "RAISE"]),
            "CALL",
            ExploitProfile::from_values(Some(0.4), Some(0.9)),
            Some(&evs),
        );
        assert_eq!(selection.source, "GTO_RUST");
    }
}
