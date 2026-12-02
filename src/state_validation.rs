//! Validateurs d'état et porte d'action (spec 020).
//!
//! Portage exact de `SanityChecker.evaluate_action_gate` et
//! `PokerStateValidator.validate`, plus sept règles pures du `SanityChecker`.
//! Le Python conserve les messages, les contextes, le journal et le callback ;
//! ce module ne renvoie que des **codes de motif** et des verdicts.
//!
//! `tests/test_state_parity.py` compare les deux sur
//! `tests/fixtures/state_parity_corpus.json`.

/// Valeur de pot « illisible » : le wrapper Python traduit l'échec de `float`
/// en `None`, traité ici comme invalide.
pub const GATE_BLOCKING_CODES: [&str; 4] = [
    "STATE_INCOHERENT",
    "ILLEGAL_ACTION",
    "MISSING_COORDINATES",
    "NOT_IN_HAND",
];

fn expected_street_for_board(board_len: usize) -> Option<&'static str> {
    match board_len {
        0 => Some("PREFLOP"),
        3 => Some("FLOP"),
        4 => Some("TURN"),
        5 => Some("RIVER"),
        _ => None,
    }
}

/// Entrées d'une évaluation de porte.
pub struct GateInput<'a> {
    pub action: &'a str,
    pub bet_size: Option<f64>,
    pub hero_cards_count: usize,
    pub board: &'a [String],
    pub pot: Option<f64>,
    pub street: &'a str,
    pub legal_actions: &'a [String],
    pub in_hand: bool,
    pub state_confidence: f64,
    pub max_pot_allowed: f64,
    pub present_coords: &'a [String],
}

/// Décide si une action peut partir. Renvoie les codes de motif dans l'ordre
/// du Python (ordre de construction, pas trié).
pub fn evaluate_action_gate(input: &GateInput<'_>) -> Vec<String> {
    let action = input.action;
    let bet_size = input.bet_size;
    let hero_cards_count = input.hero_cards_count;
    let board = input.board;
    let pot = input.pot;
    let street = input.street;
    let legal_actions = input.legal_actions;
    let in_hand = input.in_hand;
    let state_confidence = input.state_confidence;
    let max_pot_allowed = input.max_pot_allowed;
    let present_coords = input.present_coords;

    let mut codes: Vec<String> = Vec::new();

    if state_confidence < 0.45 {
        codes.push("LOW_STATE_CONFIDENCE".to_string());
    }
    if !in_hand {
        codes.push("NOT_IN_HAND".to_string());
    }
    if hero_cards_count != 2 {
        codes.push("HERO_CARDS_UNCERTAIN".to_string());
    }
    let board_len = board.len();
    if !matches!(board_len, 0 | 3 | 4 | 5) {
        codes.push("BOARD_UNCERTAIN".to_string());
    }
    if in_hand {
        if let Some(expected) = expected_street_for_board(board_len) {
            if street != expected && street != "SHOWDOWN" {
                codes.push("STATE_INCOHERENT".to_string());
            }
        }
    }

    let numeric_pot = pot.unwrap_or(-1.0);
    if numeric_pot < 0.0 || numeric_pot > max_pot_allowed {
        codes.push("POT_UNCERTAIN".to_string());
    }
    if !board.is_empty() && numeric_pot <= 0.0 {
        codes.push("MISSING_POSTFLOP_POT".to_string());
    }

    if !legal_actions.is_empty() {
        let action_upper = action.trim().to_uppercase();
        let base_actions: [(&str, &str); 9] = [
            ("RAISE_HALF", "RAISE"),
            ("RAISE_POT", "RAISE"),
            ("BET", "BET"),
            ("ALL_IN", "ALL_IN"),
            ("ALLIN", "ALL_IN"),
            ("CALL", "CALL"),
            ("CHECK", "CHECK"),
            ("FOLD", "FOLD"),
            ("RAISE", "RAISE"),
        ];
        let mut action_name = action_upper.clone();
        if !base_actions.iter().any(|(key, _)| *key == action_name) {
            for family in ["ALL_IN", "ALLIN", "BET", "RAISE"] {
                if action_name.starts_with(family) {
                    action_name = if family == "ALL_IN" || family == "ALLIN" {
                        "ALL_IN".to_string()
                    } else {
                        family.to_string()
                    };
                    break;
                }
            }
        }
        // `base_actions.get(action_name, action_intent.action)` : repli sur
        // l'action **brute** (non majusculée) quand la famille est inconnue.
        let action_base = base_actions
            .iter()
            .find(|(key, _)| *key == action_name)
            .map(|(_, base)| (*base).to_string())
            .unwrap_or_else(|| action.to_string());
        let is_legal = legal_actions
            .iter()
            .any(|legal| (*legal).contains(action_base.as_str()) || legal.as_str() == action);
        if !is_legal {
            codes.push("ILLEGAL_ACTION".to_string());
        }
    }

    let mut aggressive = action.trim().to_uppercase();
    if aggressive.starts_with("ALLIN") || aggressive.starts_with("ALL_IN") {
        aggressive = "ALL_IN".to_string();
    } else if aggressive.starts_with("BET") {
        aggressive = "BET".to_string();
    } else if aggressive.starts_with("RAISE") {
        aggressive = "RAISE".to_string();
    }
    if matches!(
        aggressive.as_str(),
        "BET" | "RAISE" | "RAISE_HALF" | "RAISE_POT" | "ALL_IN"
    ) && bet_size.is_none()
    {
        codes.push("BET_SIZE_MISSING".to_string());
    }

    for coord in required_coordinates_for_action(action) {
        if !present_coords.iter().any(|value| value == coord) {
            codes.push("MISSING_COORDINATES".to_string());
            break;
        }
    }

    codes
}

/// Coordonnées requises par action (sous-ensemble du contrat d'exécution).
pub fn required_coordinates_for_action(action_name: &str) -> Vec<&'static str> {
    match action_name {
        "FOLD" => vec!["FOLD"],
        "CALL" | "CHECK" => vec!["CALL"],
        "BET" | "RAISE" | "RAISE_HALF" | "RAISE_POT" | "ALL_IN" => vec!["BET_BOX", "BET_BTN"],
        _ => Vec::new(),
    }
}

/// Classification d'un état canonique : (label, motifs).
pub fn validate_state(
    board_len: usize,
    street: &str,
    hero_cards_count: usize,
    pot: f64,
    legal_action_count: usize,
    action_buttons_count: usize,
    state_confidence: f64,
) -> (String, Vec<String>) {
    let mut reasons: Vec<String> = Vec::new();

    if !matches!(board_len, 0 | 3 | 4 | 5) {
        reasons.push("board_count_invalid".to_string());
    }
    if let Some(expected) = expected_street_for_board(board_len) {
        if street != expected && street != "SHOWDOWN" && street != "IDLE" {
            reasons.push("street_board_mismatch".to_string());
        }
    }
    if hero_cards_count > 0 && hero_cards_count != 2 {
        reasons.push("hero_cards_unconfirmed".to_string());
    }
    if board_len > 0 && pot <= 0.0 {
        reasons.push("missing_postflop_pot".to_string());
    }
    if pot < 0.0 {
        reasons.push("negative_pot".to_string());
    }
    if legal_action_count > 0 && action_buttons_count == 0 {
        reasons.push("legal_actions_without_buttons".to_string());
    }

    const HARD: [&str; 4] = [
        "board_count_invalid",
        "street_board_mismatch",
        "hero_cards_unconfirmed",
        "negative_pot",
    ];
    let label = if reasons.iter().any(|reason| HARD.contains(&reason.as_str())) {
        "hard_invalid"
    } else if !reasons.is_empty() {
        "soft_invalid"
    } else if state_confidence < 0.6 {
        "degraded_valid"
    } else {
        "fully_valid"
    };
    (label.to_string(), reasons)
}

/// `.pot` chute sous 5 au changement de main (blindes).
pub fn is_possible_new_hand_pot(old_pot: f64, new_ocr_pot: f64) -> bool {
    if old_pot <= 0.0 || new_ocr_pot >= old_pot {
        return false;
    }
    if new_ocr_pot == 0.0 {
        return true;
    }
    new_ocr_pot <= 5.0
}

/// Le board a raccourci : possible réinitialisation.
pub fn is_possible_board_reset(old_board: &[String], new_board: &[String]) -> bool {
    !old_board.is_empty() && new_board.len() < old_board.len()
}

/// Les deux boards ne diffèrent que d'une carte, l'un préfixant l'autre.
pub fn is_same_hand_board_transition(old_board: &[String], new_board: &[String]) -> bool {
    let diff = new_board.len() as i64 - old_board.len() as i64;
    if diff.unsigned_abs() != 1 {
        return false;
    }
    if new_board.len() > old_board.len() {
        return new_board[..old_board.len()] == *old_board;
    }
    old_board[..new_board.len()] == *new_board
}

/// Une promotion de rue vers TURN/RIVER exige une confirmation multi-frame.
pub fn requires_multiframe_street_confirmation(
    current_street: &str,
    candidate_street: &str,
    current_board: &[String],
    new_board: &[String],
) -> bool {
    let expected = match candidate_street {
        "TURN" => 4,
        "RIVER" => 5,
        _ => return false,
    };
    if new_board.len() != expected {
        return false;
    }
    let order = |street: &str| -> i32 {
        match street {
            "IDLE" => 0,
            "PREFLOP" => 1,
            "FLOP" => 2,
            "TURN" => 3,
            "RIVER" => 4,
            "SHOWDOWN" => 5,
            _ => -1,
        }
    };
    if order(candidate_street) <= order(current_street) {
        return false;
    }
    new_board.len() == current_board.len() + 1
}

/// Une chute de stack assez grande pour exiger une seconde frame.
pub fn is_suspect_stack_drop(current_stack: f64, clean_stack: f64, pot: f64) -> bool {
    if current_stack <= 0.0 || clean_stack >= current_stack {
        return false;
    }
    let amount_dropped = current_stack - clean_stack;
    let drop_ratio = amount_dropped / current_stack;
    let effective_pot = pot.max(1.0);
    drop_ratio > 0.50 || amount_dropped > effective_pot * 3.0
}

/// Filtre les cartes fantômes selon la rue.
pub fn validate_board_cards(stage: &str, cards: &[String]) -> Vec<String> {
    let count = cards.len();
    let coerce = |expected: usize| -> Vec<String> {
        if count < expected {
            cards.to_vec()
        } else {
            cards[..expected].to_vec()
        }
    };
    match stage {
        "IDLE" | "PREFLOP" => {
            if count != 0 && count != 3 {
                Vec::new()
            } else {
                cards.to_vec()
            }
        }
        "FLOP" => {
            if count != 3 {
                coerce(3)
            } else {
                cards.to_vec()
            }
        }
        "TURN" => {
            if count != 3 && count != 4 {
                coerce(4)
            } else {
                cards.to_vec()
            }
        }
        "RIVER" => {
            if count != 4 && count != 5 {
                coerce(5)
            } else {
                cards.to_vec()
            }
        }
        _ => cards.to_vec(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn strings(values: &[&str]) -> Vec<String> {
        values.iter().map(|value| value.to_string()).collect()
    }

    #[test]
    fn healthy_state_is_allowed() {
        let codes = evaluate_action_gate(&GateInput {
            action: "CALL",
            bet_size: None,
            hero_cards_count: 2,
            board: &[],
            pot: Some(3.0),
            street: "PREFLOP",
            legal_actions: &strings(&["CALL", "FOLD"]),
            in_hand: true,
            state_confidence: 0.9,
            max_pot_allowed: 200_000.0,
            present_coords: &strings(&["CALL"]),
        });
        assert!(codes.is_empty(), "{codes:?}");
    }

    #[test]
    fn low_confidence_blocks() {
        let codes = evaluate_action_gate(&GateInput {
            action: "CALL",
            bet_size: None,
            hero_cards_count: 2,
            board: &[],
            pot: Some(3.0),
            street: "PREFLOP",
            legal_actions: &strings(&["CALL"]),
            in_hand: true,
            state_confidence: 0.44,
            max_pot_allowed: 200_000.0,
            present_coords: &strings(&["CALL"]),
        });
        assert_eq!(codes, vec!["LOW_STATE_CONFIDENCE"]);
    }

    #[test]
    fn bet_without_size_is_flagged() {
        let codes = evaluate_action_gate(&GateInput {
            action: "BET",
            bet_size: None,
            hero_cards_count: 2,
            board: &[],
            pot: Some(3.0),
            street: "PREFLOP",
            legal_actions: &strings(&["BET"]),
            in_hand: true,
            state_confidence: 0.9,
            max_pot_allowed: 200_000.0,
            present_coords: &strings(&["BET_BOX", "BET_BTN"]),
        });
        assert_eq!(codes, vec!["BET_SIZE_MISSING"]);
    }

    #[test]
    fn missing_coordinates_are_flagged_once() {
        let codes = evaluate_action_gate(&GateInput {
            action: "BET",
            bet_size: Some(2.0),
            hero_cards_count: 2,
            board: &[],
            pot: Some(3.0),
            street: "PREFLOP",
            legal_actions: &strings(&["BET"]),
            in_hand: true,
            state_confidence: 0.9,
            max_pot_allowed: 200_000.0,
            present_coords: &strings(&["BET_BOX"]),
        });
        assert_eq!(codes, vec!["MISSING_COORDINATES"]);
    }

    #[test]
    fn street_board_mismatch_is_hard_invalid() {
        let (label, reasons) = validate_state(3, "PREFLOP", 2, 10.0, 0, 0, 0.9);
        assert_eq!(label, "hard_invalid");
        assert!(reasons.contains(&"street_board_mismatch".to_string()));
    }

    #[test]
    fn low_confidence_without_reason_is_degraded() {
        let (label, reasons) = validate_state(0, "PREFLOP", 0, 0.0, 0, 0, 0.5);
        assert_eq!(label, "degraded_valid");
        assert!(reasons.is_empty());
    }

    #[test]
    fn new_hand_pot_rule() {
        assert!(is_possible_new_hand_pot(100.0, 3.0));
        assert!(!is_possible_new_hand_pot(100.0, 6.0));
        assert!(is_possible_new_hand_pot(100.0, 0.0));
        assert!(!is_possible_new_hand_pot(0.0, 3.0));
    }

    #[test]
    fn board_rules() {
        assert!(is_possible_board_reset(&strings(&["Ah"]), &[]));
        assert!(!is_possible_board_reset(&[], &strings(&["Ah"])));
        assert!(is_same_hand_board_transition(
            &strings(&["Ah"]),
            &strings(&["Ah", "Kd"])
        ));
        assert!(!is_same_hand_board_transition(
            &strings(&["Ah"]),
            &strings(&["Kd", "2c"])
        ));
    }

    #[test]
    fn multiframe_confirmation_rules() {
        assert!(requires_multiframe_street_confirmation(
            "FLOP",
            "TURN",
            &strings(&["Ah", "Kd", "2c"]),
            &strings(&["Ah", "Kd", "2c", "7s"])
        ));
        assert!(!requires_multiframe_street_confirmation(
            "TURN",
            "TURN",
            &strings(&["Ah", "Kd", "2c"]),
            &strings(&["Ah", "Kd", "2c", "7s"])
        ));
    }

    #[test]
    fn stack_drop_rules() {
        assert!(is_suspect_stack_drop(100.0, 40.0, 10.0));
        assert!(!is_suspect_stack_drop(100.0, 90.0, 10.0));
        assert!(!is_suspect_stack_drop(0.0, 0.0, 10.0));
    }

    #[test]
    fn board_card_filtering() {
        assert_eq!(
            validate_board_cards("PREFLOP", &strings(&["Ah"])),
            Vec::<String>::new()
        );
        assert_eq!(
            validate_board_cards("FLOP", &strings(&["Ah", "Kd", "2c", "7s"])).len(),
            3
        );
        assert_eq!(validate_board_cards("SHOWDOWN", &strings(&["Ah"])).len(), 1);
    }

    #[test]
    fn coordinates_per_action() {
        assert_eq!(required_coordinates_for_action("FOLD"), vec!["FOLD"]);
        assert_eq!(required_coordinates_for_action("CHECK"), vec!["CALL"]);
        assert_eq!(
            required_coordinates_for_action("BET"),
            vec!["BET_BOX", "BET_BTN"]
        );
        assert!(required_coordinates_for_action("").is_empty());
    }
}
