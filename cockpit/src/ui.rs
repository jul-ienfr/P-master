//! Rendu egui. Aucune décision ici : elle vient toute de `view.rs`.

use eframe::egui::{self, Color32, RichText};

use poker_cockpit::view::{CockpitView, Link, Row, Severity};

pub const BG: Color32 = Color32::from_rgb(16, 18, 22);
pub const PANEL: Color32 = Color32::from_rgb(24, 27, 33);
pub const TEXT: Color32 = Color32::from_rgb(226, 230, 236);
pub const MUTED: Color32 = Color32::from_rgb(138, 146, 158);
pub const OK: Color32 = Color32::from_rgb(74, 190, 122);
pub const WARN: Color32 = Color32::from_rgb(226, 176, 74);
pub const CRIT: Color32 = Color32::from_rgb(226, 92, 92);
pub const ACCENT: Color32 = Color32::from_rgb(96, 156, 232);

pub fn severity_color(severity: Severity) -> Color32 {
    match severity {
        Severity::Ok => OK,
        Severity::Warn => WARN,
        Severity::Critical => CRIT,
    }
}

pub fn link_color(link: &Link) -> Color32 {
    match link {
        Link::Live { .. } => OK,
        Link::Stale { .. } => WARN,
        Link::Offline | Link::Error { .. } => CRIT,
    }
}

/// Applique le thème sombre et une taille de texte lisible.
pub fn install_theme(ctx: &egui::Context) {
    let mut visuals = egui::Visuals::dark();
    visuals.panel_fill = BG;
    visuals.window_fill = PANEL;
    visuals.extreme_bg_color = PANEL;
    visuals.override_text_color = Some(TEXT);
    ctx.set_visuals(visuals);

    let mut style = (*ctx.style()).clone();
    style.spacing.item_spacing = egui::vec2(10.0, 8.0);
    style.spacing.button_padding = egui::vec2(10.0, 6.0);
    style.text_styles = [
        (egui::TextStyle::Heading, egui::FontId::proportional(20.0)),
        (egui::TextStyle::Body, egui::FontId::proportional(14.5)),
        (egui::TextStyle::Button, egui::FontId::proportional(14.0)),
        (egui::TextStyle::Small, egui::FontId::proportional(12.0)),
        (egui::TextStyle::Monospace, egui::FontId::monospace(14.0)),
    ]
    .into();
    ctx.set_style(style);
}

fn pill(ui: &mut egui::Ui, text: &str, color: Color32) {
    egui::Frame::new()
        .fill(color.gamma_multiply(0.18))
        .stroke(egui::Stroke::new(1.0, color))
        .corner_radius(egui::CornerRadius::same(6))
        .inner_margin(egui::Margin::symmetric(10, 4))
        .show(ui, |ui| {
            ui.label(RichText::new(text).color(color).strong());
        });
}

fn draw_rows(ui: &mut egui::Ui, id: &str, rows: &[Row]) {
    egui::Grid::new(id)
        .num_columns(2)
        .spacing([18.0, 6.0])
        .striped(true)
        .show(ui, |ui| {
            for row in rows {
                ui.label(RichText::new(&row.label).color(MUTED));
                let color = match row.severity {
                    Severity::Ok => TEXT,
                    other => severity_color(other),
                };
                ui.label(RichText::new(&row.value).monospace().color(color));
                ui.end_row();
            }
        });
}

fn card(ui: &mut egui::Ui, title: &str, severity: Severity, body: impl FnOnce(&mut egui::Ui)) {
    egui::Frame::new()
        .fill(PANEL)
        .stroke(egui::Stroke::new(1.0, Color32::from_rgb(40, 45, 54)))
        .corner_radius(egui::CornerRadius::same(8))
        .inner_margin(egui::Margin::same(12))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(RichText::new(title).strong().size(15.0));
                if severity != Severity::Ok {
                    ui.label(
                        RichText::new(severity.label())
                            .small()
                            .color(severity_color(severity)),
                    );
                }
            });
            ui.add_space(4.0);
            body(ui);
        });
}

/// Dessine toute l'interface.
pub fn draw(
    ctx: &egui::Context,
    view: &CockpitView,
    link: &Link,
    frozen: bool,
    fetches: u64,
    errors: u64,
) -> (bool, bool) {
    let mut force_refresh = false;
    let mut toggle_freeze = false;

    egui::TopBottomPanel::top("header")
        .frame(
            egui::Frame::new()
                .fill(PANEL)
                .inner_margin(egui::Margin::symmetric(16, 10)),
        )
        .show(ctx, |ui| {
            ui.horizontal(|ui| {
                ui.label(
                    RichText::new("POKER MASTER")
                        .strong()
                        .size(18.0)
                        .color(ACCENT),
                );
                ui.label(RichText::new("cockpit").color(MUTED));
                ui.add_space(12.0);
                pill(ui, &view.status_label, severity_color(view.severity));
                pill(ui, &link.label(), link_color(link));
                if frozen {
                    pill(ui, "figé", WARN);
                }

                ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                    if ui.button("Quitter").clicked() {
                        ctx.send_viewport_cmd(egui::ViewportCommand::Close);
                    }
                    if ui
                        .button(if frozen { "Reprendre" } else { "Figer" })
                        .on_hover_text(
                            "Fige l'affichage pour lire sans que les valeurs changent (Espace)",
                        )
                        .clicked()
                    {
                        toggle_freeze = true;
                    }
                    if ui
                        .button("Actualiser")
                        .on_hover_text("Force une requête immédiate (F5)")
                        .clicked()
                    {
                        force_refresh = true;
                    }
                    ui.label(
                        RichText::new(format!("{fetches} req · {errors} err"))
                            .small()
                            .color(MUTED),
                    );
                });
            });
            ui.add_space(4.0);
            ui.label(RichText::new(&view.subtitle).small().color(MUTED));
        });

    egui::TopBottomPanel::bottom("footer")
        .frame(
            egui::Frame::new()
                .fill(PANEL)
                .inner_margin(egui::Margin::symmetric(16, 6)),
        )
        .show(ctx, |ui| {
            ui.label(
                RichText::new(
                    "F5 actualiser · Espace figer/reprendre · API locale 127.0.0.1 uniquement",
                )
                .small()
                .color(MUTED),
            );
        });

    egui::CentralPanel::default().show(ctx, |ui| {
        ui.add_space(4.0);

        if !view.alerts.is_empty() {
            egui::Frame::new()
                .fill(CRIT.gamma_multiply(0.10))
                .stroke(egui::Stroke::new(1.0, CRIT.gamma_multiply(0.5)))
                .corner_radius(egui::CornerRadius::same(8))
                .inner_margin(egui::Margin::same(10))
                .show(ui, |ui| {
                    for alert in &view.alerts {
                        ui.label(RichText::new(format!("• {alert}")).color(CRIT));
                    }
                });
            ui.add_space(8.0);
        }

        ui.columns(2, |columns| {
            columns[0].vertical(|ui| {
                card(ui, "Table", Severity::Ok, |ui| {
                    draw_rows(ui, "table_rows", &view.table_rows);
                });
                ui.add_space(8.0);
                card(ui, "Décision", view.severity, |ui| {
                    draw_rows(ui, "decision_rows", &view.decision_rows);
                });
            });

            columns[1].vertical(|ui| {
                let gate_severity = if view
                    .gate_rows
                    .iter()
                    .any(|row| row.severity == Severity::Critical)
                {
                    Severity::Critical
                } else {
                    Severity::Ok
                };
                card(ui, "Porte d'action", gate_severity, |ui| {
                    draw_rows(ui, "gate_rows", &view.gate_rows);
                });
                ui.add_space(8.0);
                card(ui, "SLO", Severity::Ok, |ui| {
                    if view.slo_rows.is_empty() {
                        ui.label(RichText::new("aucun objectif évalué").color(MUTED));
                    } else {
                        draw_rows(ui, "slo_rows", &view.slo_rows);
                    }
                });
            });
        });
    });

    (force_refresh, toggle_freeze)
}
