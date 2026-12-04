//! Cœur testable du cockpit : modèle, client HTTP, logique de vue.
//!
//! Ces modules ne dépendent ni d'egui ni d'une fenêtre, ce qui permet de les
//! tester en CI sans écran. Le binaire (`main.rs`) ajoute le rendu.

pub mod client;
pub mod model;
pub mod view;
