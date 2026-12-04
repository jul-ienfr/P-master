//! Cockpit opérateur natif — binaire d'entrée.
//!
//! Principe : l'UI ne fait jamais d'entrée/sortie. Un fil de fond interroge
//! l'API locale ; l'UI lit un état partagé et se repeint à cadence fixe. Un
//! runtime gelé, lent ou absent ne peut donc pas figer la fenêtre.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod ui;

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use poker_cockpit::client::RuntimeClient;
use poker_cockpit::model::Snapshot;
use poker_cockpit::view::{build_view, link_state, CockpitView, Link, ViewConfig};

const DEFAULT_HOST: &str = "127.0.0.1";
const DEFAULT_PORT: u16 = 8005;
const POLL_INTERVAL: Duration = Duration::from_millis(250);
const REQUEST_TIMEOUT: Duration = Duration::from_millis(1500);

/// État partagé entre le fil de récupération et l'UI.
#[derive(Debug, Default)]
struct Shared {
    snapshot: Option<Snapshot>,
    last_error: Option<String>,
    last_ok_at: Option<Instant>,
    fetches: u64,
    errors: u64,
}

impl Shared {
    /// Âge du dernier succès, en millisecondes.
    fn age_ms(&self) -> Option<u64> {
        self.last_ok_at
            .map(|at| at.elapsed().as_millis().min(u64::MAX as u128) as u64)
    }
}

fn spawn_worker(
    shared: Arc<Mutex<Shared>>,
    force: Arc<AtomicBool>,
    host: String,
    port: u16,
) -> std::thread::JoinHandle<()> {
    std::thread::spawn(move || {
        let client = match RuntimeClient::new(&host, port, REQUEST_TIMEOUT) {
            Ok(client) => client,
            Err(err) => {
                if let Ok(mut guard) = shared.lock() {
                    guard.last_error = Some(err.to_string());
                    guard.errors += 1;
                }
                return;
            }
        };

        loop {
            let body = client.snapshot();
            if let Ok(mut guard) = shared.lock() {
                guard.fetches += 1;
                match body {
                    Ok(text) => match Snapshot::parse(&text) {
                        Ok(snapshot) => {
                            guard.snapshot = Some(snapshot);
                            guard.last_ok_at = Some(Instant::now());
                            guard.last_error = None;
                        }
                        Err(err) => {
                            guard.errors += 1;
                            guard.last_error = Some(format!("snapshot illisible : {err}"));
                        }
                    },
                    Err(err) => {
                        guard.errors += 1;
                        guard.last_error = Some(err.to_string());
                    }
                }
            }

            // Sommeil court, interrompu par une demande d'actualisation.
            let deadline = Instant::now() + POLL_INTERVAL;
            while Instant::now() < deadline {
                if force.swap(false, Ordering::Relaxed) {
                    break;
                }
                std::thread::sleep(Duration::from_millis(20));
            }
        }
    })
}

struct CockpitApp {
    shared: Arc<Mutex<Shared>>,
    force: Arc<AtomicBool>,
    config: ViewConfig,
    frozen: Option<Snapshot>,
}

impl CockpitApp {
    fn new(cc: &eframe::CreationContext<'_>, host: String, port: u16) -> Self {
        ui::install_theme(&cc.egui_ctx);
        let shared = Arc::new(Mutex::new(Shared::default()));
        let force = Arc::new(AtomicBool::new(false));
        spawn_worker(Arc::clone(&shared), Arc::clone(&force), host, port);
        Self {
            shared,
            force,
            config: ViewConfig::default(),
            frozen: None,
        }
    }

    fn view(&self) -> (CockpitView, Link, u64, u64) {
        let (snapshot, age, error, fetches, errors) = {
            let guard = self.shared.lock().expect("état partagé empoisonné");
            (
                guard.snapshot.clone(),
                guard.age_ms(),
                guard.last_error.clone(),
                guard.fetches,
                guard.errors,
            )
        };
        let link = link_state(age, error.as_deref(), &self.config);
        let source = self.frozen.as_ref().or(snapshot.as_ref());
        (build_view(source, &self.config), link, fetches, errors)
    }
}

impl eframe::App for CockpitApp {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        let (view, link, fetches, errors) = self.view();
        let (force, toggle_freeze) =
            ui::draw(ctx, &view, &link, self.frozen.is_some(), fetches, errors);

        if force {
            self.force.store(true, Ordering::Relaxed);
        }
        if toggle_freeze {
            if self.frozen.is_some() {
                self.frozen = None;
            } else {
                self.frozen = self
                    .shared
                    .lock()
                    .ok()
                    .and_then(|guard| guard.snapshot.clone());
            }
        }

        if ctx.input(|input| input.key_pressed(egui::Key::F5)) {
            self.force.store(true, Ordering::Relaxed);
        }
        if ctx.input(|input| input.key_pressed(egui::Key::Space)) {
            if self.frozen.is_some() {
                self.frozen = None;
            } else {
                self.frozen = self
                    .shared
                    .lock()
                    .ok()
                    .and_then(|guard| guard.snapshot.clone());
            }
        }

        // Repeint à cadence fixe : l'affichage reste vivant sans dépendre de
        // la réactivité d'un événement.
        ctx.request_repaint_after(Duration::from_millis(200));
    }
}

fn main() -> eframe::Result {
    let host = std::env::var("POKER_RUNTIME_HOST").unwrap_or_else(|_| DEFAULT_HOST.to_string());
    let port = std::env::var("POKER_RUNTIME_PORT")
        .ok()
        .and_then(|value| value.parse().ok())
        .unwrap_or(DEFAULT_PORT);

    let options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([1180.0, 760.0])
            .with_min_inner_size([900.0, 560.0])
            .with_title("Poker Master · Cockpit"),
        ..Default::default()
    };

    eframe::run_native(
        "Poker Master · Cockpit",
        options,
        Box::new(move |cc| Ok(Box::new(CockpitApp::new(cc, host, port)))),
    )
}
