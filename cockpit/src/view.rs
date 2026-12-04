//! Vue dérivée du snapshot : toute la logique d'affichage, testable sans écran.
//!
//! L'UI (`ui.rs`) ne fait que dessiner ce que ce module produit. C'est ce qui
//! rend le cockpit vérifiable en CI : les décisions « qu'est-ce qu'on montre,
//! avec quelle gravité, quel texte » sont des fonctions pures, couvertes par
//! des tests, pas des branches enfouies dans le rendu.

use crate::model::{card_label, Gate, SloObjective, Snapshot};

/// Gravité d'ensemble affichée en tête.
#[derive(Debug, Clone, Copy, Default, PartialEq, Eq, PartialOrd, Ord)]
pub enum Severity {
    #[default]
    Ok,
    Warn,
    Critical,
}

impl Severity {
    pub fn label(self) -> &'static str {
        match self {
            Severity::Ok => "OK",
            Severity::Warn => "ATTENTION",
            Severity::Critical => "CRITIQUE",
        }
    }
}

/// État du lien avec le runtime.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum Link {
    /// Aucun snapshot reçu depuis le démarrage du cockpit.
    Offline,
    /// Snapshot reçu il y a `age_ms`.
    Live { age_ms: u64 },
    /// Snapshot reçu mais trop vieux : l'information n'est plus fraîche.
    Stale { age_ms: u64 },
    /// La dernière tentative a échoué.
    Error { message: String },
}

impl Link {
    pub fn label(&self) -> String {
        match self {
            Link::Offline => "hors ligne".to_string(),
            Link::Live { age_ms } => format!("en ligne · {}", format_age(*age_ms)),
            Link::Stale { age_ms } => format!("périmé · {}", format_age(*age_ms)),
            Link::Error { message } => format!("erreur · {message}"),
        }
    }

    pub fn is_usable(&self) -> bool {
        matches!(self, Link::Live { .. })
    }
}

/// Seuils de fraîcheur et de gravité, réglables sans toucher au rendu.
#[derive(Debug, Clone, Copy)]
pub struct ViewConfig {
    /// Au-delà de cet âge, un snapshot est « périmé ».
    pub stale_after_ms: u64,
    /// Sous cette confiance de décision, on signale sans bloquer.
    pub low_confidence: f64,
}

impl Default for ViewConfig {
    fn default() -> Self {
        Self {
            stale_after_ms: 3_000,
            low_confidence: 0.60,
        }
    }
}

/// Ligne prête à afficher : libellé fixe, valeur, gravité éventuelle.
#[derive(Debug, Clone, PartialEq)]
pub struct Row {
    pub label: String,
    pub value: String,
    pub severity: Severity,
}

impl Row {
    fn plain(label: &str, value: impl Into<String>) -> Self {
        Self {
            label: label.to_string(),
            value: value.into(),
            severity: Severity::Ok,
        }
    }

    fn flagged(label: &str, value: impl Into<String>, severity: Severity) -> Self {
        Self {
            label: label.to_string(),
            value: value.into(),
            severity,
        }
    }
}

/// Tout ce que l'UI dessine, calculé une fois par snapshot.
#[derive(Debug, Clone, Default)]
pub struct CockpitView {
    pub status_label: String,
    pub subtitle: String,
    pub severity: Severity,
    pub table_rows: Vec<Row>,
    pub decision_rows: Vec<Row>,
    pub gate_rows: Vec<Row>,
    pub slo_rows: Vec<Row>,
    pub alerts: Vec<String>,
}

// --------------------------------------------------------------------------- //
// Formatage
// --------------------------------------------------------------------------- //

pub fn format_age(age_ms: u64) -> String {
    if age_ms < 1_000 {
        format!("{age_ms} ms")
    } else if age_ms < 60_000 {
        format!("{:.1} s", age_ms as f64 / 1000.0)
    } else {
        format!("{:.1} min", age_ms as f64 / 60_000.0)
    }
}

pub fn format_ms(value: Option<f64>) -> String {
    match value {
        None => "—".to_string(),
        Some(v) if !v.is_finite() => "—".to_string(),
        Some(v) if v < 0.0 => "—".to_string(),
        Some(v) if v < 1_000.0 => format!("{v:.0} ms"),
        Some(v) => format!("{:.2} s", v / 1000.0),
    }
}

pub fn format_bb(value: Option<f64>) -> String {
    match value {
        Some(v) if v.is_finite() => format!("{v:.1} bb"),
        _ => "—".to_string(),
    }
}

/// `ratio` attendu entre 0 et 1 ; rendu en pourcentage.
pub fn format_pct(ratio: Option<f64>) -> String {
    match ratio {
        Some(v) if v.is_finite() && v >= 0.0 => format!("{:.1} %", v * 100.0),
        _ => "—".to_string(),
    }
}

pub fn format_cards(cards: &[serde_json::Value]) -> String {
    if cards.is_empty() {
        return "—".to_string();
    }
    cards.iter().map(card_label).collect::<Vec<_>>().join(" ")
}

// --------------------------------------------------------------------------- //
// Décisions de gravité
// --------------------------------------------------------------------------- //

fn slo_is_breached(objective: &SloObjective) -> bool {
    objective.status.as_deref() == Some("breached")
}

fn slo_is_insufficient(objective: &SloObjective) -> bool {
    objective.status.as_deref() == Some("insufficient_data")
}

/// Gravité de l'**état du moteur**, indépendante de la liaison.
///
/// Précédence : critique > avertissement > ok. Les règles sont explicites et
/// testées ; une condition critique ne peut pas être masquée par un « ok »
/// ailleurs dans le snapshot.
pub fn engine_severity(snapshot: &Snapshot, config: &ViewConfig) -> Severity {
    let mut severity = Severity::Ok;

    // Critique : ce qui empêche ou dégrade une décision réelle.
    if !snapshot.degraded_reasons.is_empty() {
        severity = Severity::Critical;
    }
    if snapshot.decision.fallback_used {
        severity = Severity::Critical;
    }
    if !snapshot.gate.allowed && snapshot.tracker.in_hand {
        severity = Severity::Critical;
    }
    if snapshot.slo.objectives.iter().any(slo_is_breached) {
        severity = Severity::Critical;
    }

    if severity == Severity::Critical {
        return severity;
    }

    // Avertissement : ce qui mérite l'œil sans bloquer.
    if !snapshot.decision.warnings.is_empty() {
        severity = Severity::Warn;
    }
    if snapshot.operator.paused {
        severity = Severity::Warn;
    }
    if let Some(confidence) = snapshot.decision.confidence {
        if confidence.is_finite() && confidence < config.low_confidence {
            severity = Severity::Warn;
        }
    }
    if snapshot.slo.objectives.iter().any(slo_is_insufficient) {
        severity = Severity::Warn;
    }

    severity
}

/// État de la liaison, dérivé de l'âge du dernier succès et de la dernière erreur.
pub fn link_state(
    last_ok_age_ms: Option<u64>,
    last_error: Option<&str>,
    config: &ViewConfig,
) -> Link {
    match (last_ok_age_ms, last_error) {
        (None, _) => Link::Offline,
        (Some(age), Some(error)) => Link::Error {
            message: format!("{error} (dernier contact il y a {})", format_age(age)),
        },
        (Some(age), None) if age > config.stale_after_ms => Link::Stale { age_ms: age },
        (Some(age), None) => Link::Live { age_ms: age },
    }
}

fn status_label(snapshot: &Snapshot) -> String {
    if !snapshot.is_running {
        return "ARRÊTÉ".to_string();
    }
    if snapshot.operator.paused {
        return "EN PAUSE".to_string();
    }
    match snapshot.operator.status.as_deref() {
        Some("ready") => "EN COURS".to_string(),
        Some("observation") => "OBSERVATION".to_string(),
        Some("shadow") => "SHADOW".to_string(),
        Some("assisted") => "ASSISTÉ".to_string(),
        Some("manual_override") => "OVERRIDE".to_string(),
        Some("go_live_blocked") => "GO-LIVE BLOQUÉ".to_string(),
        Some("offline") => "HORS LIGNE".to_string(),
        Some(other) => other.to_uppercase(),
        None => "EN COURS".to_string(),
    }
}

// --------------------------------------------------------------------------- //
// Construction de la vue
// --------------------------------------------------------------------------- //

/// Construit la vue complète. `None` produit une vue vide, jamais des zéros :
/// afficher « 0 bb » quand on ne sait rien serait mentir.
pub fn build_view(snapshot: Option<&Snapshot>, config: &ViewConfig) -> CockpitView {
    let Some(snapshot) = snapshot else {
        return CockpitView {
            status_label: "HORS LIGNE".to_string(),
            subtitle: "aucune donnée reçue du runtime".to_string(),
            severity: Severity::Ok,
            alerts: vec!["Runtime injoignable : aucune valeur affichée.".to_string()],
            ..CockpitView::default()
        };
    };

    let mut table_rows = vec![
        Row::plain(
            "Rue",
            snapshot
                .tracker
                .street
                .clone()
                .unwrap_or_else(|| "—".into()),
        ),
        Row::plain("Board", format_cards(&snapshot.tracker.board)),
        Row::plain("Héros", format_cards(&snapshot.tracker.hero_cards)),
        Row::plain("Pot", format_bb(snapshot.tracker.pot)),
        Row::plain(
            "Stack effectif",
            format_bb(snapshot.decision.effective_stack),
        ),
        Row::plain(
            "Position",
            snapshot
                .decision
                .hero_position
                .clone()
                .unwrap_or_else(|| "—".into()),
        ),
        Row::plain(
            "Confiance état",
            format_pct(snapshot.tracker.state_confidence),
        ),
    ];
    if snapshot.tracker.legal_actions.is_empty() {
        table_rows.push(Row::plain("Actions légales", "—"));
    } else {
        table_rows.push(Row::plain(
            "Actions légales",
            snapshot.tracker.legal_actions.join(", "),
        ));
    }

    let mut decision_rows = vec![
        Row::plain(
            "Action",
            snapshot
                .decision
                .action
                .clone()
                .unwrap_or_else(|| "—".into()),
        ),
        Row::plain(
            "Source",
            snapshot
                .decision
                .source
                .clone()
                .unwrap_or_else(|| "—".into()),
        ),
        Row::plain(
            "Backend",
            snapshot
                .decision
                .backend
                .clone()
                .unwrap_or_else(|| "—".into()),
        ),
        Row::plain("Latence", format_ms(snapshot.decision.elapsed_ms)),
        Row::plain("Confiance", format_pct(snapshot.decision.confidence)),
    ];
    if snapshot.decision.cache_hit {
        decision_rows.push(Row::plain("Cache", "touché"));
    }
    if snapshot.decision.fallback_used {
        decision_rows.push(Row::flagged(
            "Repli",
            snapshot
                .decision
                .fallback_reason
                .clone()
                .unwrap_or_else(|| "oui, sans raison tracée".into()),
            Severity::Critical,
        ));
    }

    let mut gate_rows = vec![Row::flagged(
        "Verdict",
        if snapshot.gate.allowed {
            "autorisé"
        } else {
            "bloqué"
        },
        if snapshot.gate.allowed {
            Severity::Ok
        } else {
            Severity::Critical
        },
    )];
    if let Some(status) = snapshot.gate.status.as_deref() {
        gate_rows.push(Row::plain("Statut", status));
    }
    if snapshot.gate.reasons.is_empty() {
        gate_rows.push(Row::plain("Motifs", "—"));
    } else {
        for reason in &snapshot.gate.reasons {
            gate_rows.push(Row::flagged(
                "Motif",
                reason
                    .code
                    .clone()
                    .or_else(|| reason.message.clone())
                    .unwrap_or_else(|| "inconnu".into()),
                Severity::Critical,
            ));
        }
    }

    let slo_rows = snapshot
        .slo
        .objectives
        .iter()
        .map(|objective| {
            let severity = match objective.status.as_deref() {
                Some("breached") => Severity::Critical,
                Some("insufficient_data") => Severity::Warn,
                Some("ignored") => Severity::Warn,
                _ => Severity::Ok,
            };
            let value = match (
                objective.value,
                objective.target,
                objective.operator.as_deref(),
            ) {
                (Some(value), Some(target), Some(operator)) => {
                    format!("{value:.4} {operator} {target:.4}")
                }
                (None, Some(target), Some(operator)) => format!("— {operator} {target:.4}"),
                _ => "—".to_string(),
            };
            Row::flagged(
                objective.name.as_deref().unwrap_or("objectif"),
                format!("{value} · {}", objective.status.as_deref().unwrap_or("?")),
                severity,
            )
        })
        .collect();

    let mut alerts = Vec::new();
    for reason in &snapshot.degraded_reasons {
        alerts.push(format!("Dégradé : {reason}"));
    }
    for objective in &snapshot.slo.objectives {
        if slo_is_breached(objective) {
            alerts.push(format!(
                "SLO franchi : {}",
                objective.name.as_deref().unwrap_or("inconnu")
            ));
        }
    }
    for warning in &snapshot.decision.warnings {
        alerts.push(format!("Avertissement : {}", warning_text(warning)));
    }

    let subtitle = {
        let mut parts = vec![format!(
            "backend {}",
            snapshot
                .active_solver_backend
                .clone()
                .or_else(|| snapshot.decision.backend.clone())
                .unwrap_or_else(|| "inconnu".into())
        )];
        if let Some(stage) = snapshot.loop_stage.as_deref() {
            parts.push(format!("étage {stage}"));
        }
        if let Some(port) = snapshot.runtime_api_port {
            parts.push(format!("port {port}"));
        }
        if !snapshot.tables.is_empty() {
            parts.push(format!("{} table(s)", snapshot.tables.len()));
        }
        parts.join(" · ")
    };

    CockpitView {
        status_label: status_label(snapshot),
        subtitle,
        severity: engine_severity(snapshot, config),
        table_rows,
        decision_rows,
        gate_rows,
        slo_rows,
        alerts,
    }
}

fn warning_text(warning: &serde_json::Value) -> String {
    match warning {
        serde_json::Value::String(text) => text.clone(),
        serde_json::Value::Object(map) => map
            .get("code")
            .or_else(|| map.get("message"))
            .and_then(serde_json::Value::as_str)
            .map(str::to_string)
            .unwrap_or_else(|| warning.to_string()),
        other => other.to_string(),
    }
}

/// Résumé du verdict de porte, pour l'affichage compact.
pub fn gate_summary(gate: &Gate) -> String {
    if gate.allowed {
        "autorisé".to_string()
    } else if let Some(first) = gate.reasons.first() {
        format!(
            "bloqué · {}",
            first.code.clone().unwrap_or_else(|| "motif inconnu".into())
        )
    } else {
        "bloqué".to_string()
    }
}
