//! Modèle du snapshot runtime, tolérant aux évolutions.
//!
//! Le runtime (`src/bot/operator_snapshot.py`) peut gagner des champs à tout
//! moment. Chaque champ est donc optionnel ou porte `#[serde(default)]` : un
//! snapshot plus récent ne doit jamais faire planter le cockpit, il doit
//! simplement afficher ce qu'il connaît. Les parties non modélisées restent en
//! `serde_json::Value` pour être inspectables.

use serde::Deserialize;
use serde_json::Value;

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct Snapshot {
    pub generated_at: Option<String>,
    pub session_id: Option<String>,
    pub is_running: bool,
    pub app_name: Option<String>,
    pub service: Option<String>,
    pub version: Option<String>,
    pub runtime_api_port: Option<u16>,
    pub tracker: Tracker,
    pub gate: Gate,
    pub decision: Decision,
    pub operator: Operator,
    pub go_live_gate: Value,
    pub slo: SloBlock,
    pub health: Value,
    pub active_solver_backend: Option<String>,
    pub degraded_reasons: Vec<String>,
    pub last_success_at: Option<String>,
    pub loop_stage: Option<String>,
    pub history: History,
    pub tables: Vec<Value>,
    pub readiness: Value,
    pub canonical_spot: Option<Value>,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct Tracker {
    pub street: Option<String>,
    pub board: Vec<Value>,
    pub hero_cards: Vec<Value>,
    pub pot: Option<f64>,
    pub in_hand: bool,
    pub legal_actions: Vec<String>,
    pub state_confidence: Option<f64>,
    pub action_history: Vec<Value>,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct Gate {
    pub allowed: bool,
    pub status: Option<String>,
    pub reasons: Vec<GateReason>,
    pub confidence: Option<f64>,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct GateReason {
    pub code: Option<String>,
    pub message: Option<String>,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct Decision {
    pub action: Option<String>,
    pub source: Option<String>,
    pub confidence: Option<f64>,
    pub cache_hit: bool,
    pub fallback_used: bool,
    pub fallback_reason: Option<String>,
    pub warnings: Vec<Value>,
    pub incidents: Vec<Value>,
    pub elapsed_ms: Option<f64>,
    pub backend: Option<String>,
    pub spot_id: Option<String>,
    pub street: Option<String>,
    pub hero_position: Option<String>,
    pub effective_stack: Option<f64>,
    pub villain_name: Option<String>,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct Operator {
    pub status: Option<String>,
    pub paused: bool,
    pub assisted_mode_enabled: bool,
    pub observation_mode_enabled: bool,
    pub shadow_mode_enabled: bool,
    pub manual_override_enabled: bool,
    pub profile_name: Option<String>,
    pub surface: Option<String>,
    pub capture_source: Option<String>,
    pub updated_at: Option<String>,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct SloBlock {
    pub objectives: Vec<SloObjective>,
    pub alerts: Vec<Value>,
    pub evaluated_at: Option<String>,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct SloObjective {
    pub name: Option<String>,
    pub metric: Option<String>,
    pub operator: Option<String>,
    pub target: Option<f64>,
    pub value: Option<f64>,
    pub samples: Option<i64>,
    pub status: Option<String>,
    pub reason: Option<String>,
    pub severity: Option<String>,
}

#[derive(Debug, Clone, Default, Deserialize)]
#[serde(default)]
pub struct History {
    pub events: Vec<Value>,
    pub decisions: Vec<Value>,
    pub incidents: Vec<Value>,
    pub metrics: Vec<Value>,
}

impl Snapshot {
    /// Désérialise un snapshot ; les champs inconnus sont ignorés.
    pub fn parse(json: &str) -> Result<Self, serde_json::Error> {
        serde_json::from_str(json)
    }
}

/// Compte les cartes d'un tableau de cartes, quel que soit le format d'entrée.
///
/// Le runtime envoie tantôt des chaînes (`"Ah"`), tantôt des objets de
/// détection ; on ne veut ni supposer ni paniquer.
pub fn card_count(cards: &[Value]) -> usize {
    cards.len()
}

/// Rend une carte sous forme de texte lisible, ou `"?"` si le format est inconnu.
pub fn card_label(card: &Value) -> String {
    match card {
        Value::String(text) => text.clone(),
        Value::Object(map) => map
            .get("class_name")
            .or_else(|| map.get("label"))
            .or_else(|| map.get("name"))
            .and_then(Value::as_str)
            .map(str::to_string)
            .unwrap_or_else(|| "?".to_string()),
        Value::Null => "?".to_string(),
        other => other.to_string(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn parses_a_minimal_snapshot_without_panicking() {
        let snapshot = Snapshot::parse("{}").expect("objet vide accepté");
        assert!(!snapshot.is_running);
        assert!(snapshot.decision.action.is_none());
    }

    #[test]
    fn ignores_unknown_fields() {
        let snapshot = Snapshot::parse(r#"{"is_running": true, "champ_inconnu": {"x": 1}}"#)
            .expect("champ inconnu toléré");
        assert!(snapshot.is_running);
    }

    #[test]
    fn parses_the_real_shape() {
        let json = include_str!("../tests/fixtures/snapshot_nominal.json");
        let snapshot = Snapshot::parse(json).expect("snapshot nominal lisible");
        assert!(snapshot.is_running);
        assert_eq!(snapshot.decision.action.as_deref(), Some("RAISE"));
        assert!(snapshot.gate.allowed);
        assert_eq!(snapshot.tracker.street.as_deref(), Some("FLOP"));
        assert_eq!(snapshot.slo.objectives.len(), 3);
    }

    #[test]
    fn card_label_handles_strings_and_objects() {
        assert_eq!(card_label(&serde_json::json!("Ah")), "Ah");
        assert_eq!(
            card_label(&serde_json::json!({"class_name": "Kh", "confidence": 0.9})),
            "Kh"
        );
        assert_eq!(card_label(&serde_json::json!(null)), "?");
    }
}
