//! Tests de la vue dérivée : gravité, fraîcheur, formatage, absence de données.
//!
//! Tout passe par des snapshots JSON, comme le fait le runtime. Aucun écran,
//! aucune horloge système : ce qui est vérifié ici est bien la logique, pas la
//! machine.

use poker_cockpit::model::Snapshot;
use poker_cockpit::view::{
    build_view, engine_severity, format_age, format_bb, format_cards, format_ms, format_pct,
    gate_summary, link_state, Link, Severity, ViewConfig,
};

fn nominal() -> Snapshot {
    Snapshot::parse(include_str!("fixtures/snapshot_nominal.json")).expect("fixture lisible")
}

fn config() -> ViewConfig {
    ViewConfig::default()
}

// --------------------------------------------------------------------------- //
// Formatage
// --------------------------------------------------------------------------- //

#[test]
fn formats_durations_by_scale() {
    assert_eq!(format_ms(None), "—");
    assert_eq!(format_ms(Some(642.0)), "642 ms");
    assert_eq!(format_ms(Some(1_240.0)), "1.24 s");
    assert_eq!(format_ms(Some(f64::NAN)), "—");
    assert_eq!(format_ms(Some(-5.0)), "—");
}

#[test]
fn formats_percentages_and_stacks() {
    assert_eq!(format_pct(Some(0.88)), "88.0 %");
    assert_eq!(format_pct(None), "—");
    assert_eq!(format_bb(Some(87.0)), "87.0 bb");
    assert_eq!(format_bb(None), "—");
}

#[test]
fn formats_cards_and_missing_values() {
    let cards = vec![serde_json::json!("Ah"), serde_json::json!("Kd")];
    assert_eq!(format_cards(&cards), "Ah Kd");
    assert_eq!(format_cards(&[]), "—");
}

#[test]
fn formats_ages() {
    assert_eq!(format_age(250), "250 ms");
    assert_eq!(format_age(2_500), "2.5 s");
    assert_eq!(format_age(90_000), "1.5 min");
}

// --------------------------------------------------------------------------- //
// Liaison
// --------------------------------------------------------------------------- //

#[test]
fn link_is_offline_without_any_contact() {
    assert_eq!(link_state(None, None, &config()), Link::Offline);
}

#[test]
fn link_is_live_then_stale() {
    assert_eq!(
        link_state(Some(200), None, &config()),
        Link::Live { age_ms: 200 }
    );
    assert_eq!(
        link_state(Some(5_000), None, &config()),
        Link::Stale { age_ms: 5_000 }
    );
}

#[test]
fn link_reports_an_error_even_with_old_data() {
    let link = link_state(Some(1_000), Some("connexion impossible"), &config());
    match link {
        Link::Error { message } => {
            assert!(message.contains("connexion impossible"));
            assert!(message.contains("1.0 s"), "{message}");
        }
        other => panic!("attendu: erreur, obtenu: {other:?}"),
    }
}

// --------------------------------------------------------------------------- //
// Gravité
// --------------------------------------------------------------------------- //

#[test]
fn nominal_snapshot_is_ok() {
    assert_eq!(engine_severity(&nominal(), &config()), Severity::Ok);
}

#[test]
fn blocked_gate_during_a_hand_is_critical() {
    let mut snapshot = nominal();
    snapshot.gate.allowed = false;
    snapshot.tracker.in_hand = true;
    assert_eq!(engine_severity(&snapshot, &config()), Severity::Critical);
}

#[test]
fn blocked_gate_outside_a_hand_is_not_critical() {
    let mut snapshot = nominal();
    snapshot.gate.allowed = false;
    snapshot.tracker.in_hand = false;
    assert_ne!(engine_severity(&snapshot, &config()), Severity::Critical);
}

#[test]
fn fallback_is_critical() {
    let mut snapshot = nominal();
    snapshot.decision.fallback_used = true;
    snapshot.decision.fallback_reason = Some("solver_timeout".into());
    assert_eq!(engine_severity(&snapshot, &config()), Severity::Critical);
}

#[test]
fn degraded_reason_is_critical() {
    let mut snapshot = nominal();
    snapshot.degraded_reasons = vec!["db".into()];
    assert_eq!(engine_severity(&snapshot, &config()), Severity::Critical);
}

#[test]
fn breached_slo_is_critical() {
    let mut snapshot = nominal();
    snapshot.slo.objectives[0].status = Some("breached".into());
    assert_eq!(engine_severity(&snapshot, &config()), Severity::Critical);
}

#[test]
fn warnings_are_a_warning_not_a_critical() {
    let mut snapshot = nominal();
    snapshot.decision.warnings = vec![serde_json::json!("low_confidence_range")];
    assert_eq!(engine_severity(&snapshot, &config()), Severity::Warn);
}

#[test]
fn low_confidence_is_a_warning() {
    let mut snapshot = nominal();
    snapshot.decision.confidence = Some(0.42);
    assert_eq!(engine_severity(&snapshot, &config()), Severity::Warn);
}

#[test]
fn critical_wins_over_warning() {
    let mut snapshot = nominal();
    snapshot.decision.warnings = vec![serde_json::json!("avertissement")];
    snapshot.decision.fallback_used = true;
    assert_eq!(engine_severity(&snapshot, &config()), Severity::Critical);
}

#[test]
fn paused_operator_is_a_warning() {
    let mut snapshot = nominal();
    snapshot.operator.paused = true;
    assert_eq!(engine_severity(&snapshot, &config()), Severity::Warn);
}

// --------------------------------------------------------------------------- //
// Vue complète
// --------------------------------------------------------------------------- //

#[test]
fn nominal_view_shows_real_values() {
    let view = build_view(Some(&nominal()), &config());
    assert_eq!(view.status_label, "EN COURS");
    assert_eq!(view.severity, Severity::Ok);
    assert!(view.alerts.is_empty());

    let action = view
        .decision_rows
        .iter()
        .find(|row| row.label == "Action")
        .expect("ligne Action");
    assert_eq!(action.value, "RAISE");

    let board = view
        .table_rows
        .iter()
        .find(|row| row.label == "Board")
        .expect("ligne Board");
    assert_eq!(board.value, "2c 7d Ts");
}

#[test]
fn no_snapshot_means_no_invented_values() {
    let view = build_view(None, &config());
    assert_eq!(view.status_label, "HORS LIGNE");
    assert!(view.table_rows.is_empty());
    assert!(view.decision_rows.is_empty());
    assert_eq!(view.alerts.len(), 1);
    assert!(view.alerts[0].contains("injoignable"));
}

#[test]
fn stopped_runtime_is_labelled_as_such() {
    let mut snapshot = nominal();
    snapshot.is_running = false;
    let view = build_view(Some(&snapshot), &config());
    assert_eq!(view.status_label, "ARRÊTÉ");
}

#[test]
fn paused_runtime_is_labelled_as_such() {
    let mut snapshot = nominal();
    snapshot.operator.paused = true;
    let view = build_view(Some(&snapshot), &config());
    assert_eq!(view.status_label, "EN PAUSE");
}

#[test]
fn gate_reasons_become_critical_rows() {
    let mut snapshot = nominal();
    snapshot.gate.allowed = false;
    snapshot.gate.status = Some("blocked".into());
    snapshot.gate.reasons = vec![
        poker_cockpit::model::GateReason {
            code: Some("ILLEGAL_ACTION".into()),
            message: None,
        },
        poker_cockpit::model::GateReason {
            code: Some("MISSING_COORDINATES".into()),
            message: None,
        },
    ];
    let view = build_view(Some(&snapshot), &config());
    let motifs: Vec<_> = view
        .gate_rows
        .iter()
        .filter(|row| row.label == "Motif")
        .map(|row| row.value.as_str())
        .collect();
    assert_eq!(motifs, vec!["ILLEGAL_ACTION", "MISSING_COORDINATES"]);
    assert!(view
        .gate_rows
        .iter()
        .any(|row| row.severity == Severity::Critical));
}

#[test]
fn fallback_reason_is_shown_or_explicitly_absent() {
    let mut snapshot = nominal();
    snapshot.decision.fallback_used = true;
    snapshot.decision.fallback_reason = None;
    let view = build_view(Some(&snapshot), &config());
    let repli = view
        .decision_rows
        .iter()
        .find(|row| row.label == "Repli")
        .expect("ligne Repli");
    assert!(repli.value.contains("sans raison"), "{}", repli.value);
}

#[test]
fn slo_rows_carry_their_status_and_severity() {
    let mut snapshot = nominal();
    snapshot.slo.objectives[1].status = Some("insufficient_data".into());
    let view = build_view(Some(&snapshot), &config());
    let row = view
        .slo_rows
        .iter()
        .find(|row| row.label == "fallback_rate")
        .expect("ligne fallback_rate");
    assert!(row.value.contains("insufficient_data"));
    assert_eq!(row.severity, Severity::Warn);
}

#[test]
fn gate_summary_names_the_first_reason() {
    let mut snapshot = nominal();
    snapshot.gate.allowed = false;
    snapshot.gate.reasons = vec![poker_cockpit::model::GateReason {
        code: Some("STATE_INCOHERENT".into()),
        message: None,
    }];
    assert_eq!(gate_summary(&snapshot.gate), "bloqué · STATE_INCOHERENT");
}
