# Cockpit opérateur — natif Rust (egui)

Fenêtre unique, sans webview, qui affiche l'état du runtime en direct et rien de
plus. Elle remplace l'usage « surveiller la partie » du site React ; celui-ci
reste pour l'analyse hors session.

## Pourquoi un cockpit natif

| Contrainte | Réponse |
|---|---|
| **Fiable** | Aucune valeur inventée : sans snapshot, l'écran dit « hors ligne » et n'affiche ni zéro ni dernière valeur. Un snapshot périmé est étiqueté. La gravité a une précédence explicite et testée (critique > avertissement > ok). |
| **Performante** | Aucune E/S dans le fil d'affichage : un fil de fond interroge l'API toutes les 250 ms, l'UI lit un état partagé et se repeint à cadence fixe. Un runtime gelé ne fige pas la fenêtre. Client HTTP maison (pas de TLS/HTTP complet) pour un aller-retour localhost. |
| **Qualité** | La logique d'affichage est séparée du rendu (`view.rs`) et couverte par 41 tests — dont un aller-retour réel contre un serveur local éphémère. |
| **Ergonomie** | Une seule vue, pas de navigation. Valeurs en monospace, gravité colorée, alerte en bandeau. `F5` force une actualisation, `Espace` fige l'affichage pour lire sans que les chiffres bougent. |

## Ce qu'il affiche

- **En-tête** : état du moteur (`EN COURS`, `EN PAUSE`, `ARRÊTÉ`…), état du lien
  avec son âge, compteurs de requêtes et d'erreurs.
- **Table** : rue, board, cartes du héros, pot, stack effectif, position,
  confiance d'état, actions légales.
- **Décision** : action, source, backend, latence, confiance, cache, repli.
- **Porte d'action** : verdict et **codes de motif** — les mêmes que
  `src/state_validation.rs`.
- **SLO** : chaque objectif avec sa valeur, sa cible et son statut.
- **Bandeau d'alertes** : raisons de dégradation, SLO franchis, avertissements.

## Lancer

```powershell
cargo run --release --manifest-path .\cockpit\Cargo.toml
```

Ou le binaire déjà construit : `cockpit\target\release\poker-cockpit.exe`.

Variables d'environnement (facultatives) :

| Variable | Défaut | Rôle |
|---|---|---|
| `POKER_RUNTIME_HOST` | `127.0.0.1` | Hôte de l'API — **toute adresse non locale est refusée** |
| `POKER_RUNTIME_PORT` | `8005` | Port de l'API runtime |

L'API est celle du runtime (`src/api/server.py`) : le cockpit lit
`/runtime-snapshot`. Il n'écrit rien : aucune commande n'est envoyée au bot.

## Vérifier

```powershell
cargo test  --manifest-path .\cockpit\Cargo.toml    # 41 tests
cargo clippy --manifest-path .\cockpit\Cargo.toml --all-targets -- -D warnings
cargo fmt --manifest-path .\cockpit\Cargo.toml --all --check
```

## Structure

```
cockpit/
├── src/lib.rs        # cœur sans GUI : model, client, view
├── src/model.rs      # snapshot runtime, tolérant aux champs inconnus
├── src/client.rs     # HTTP/1.1 local, loopback uniquement, chunked géré
├── src/view.rs       # gravité, fraîcheur, formatage, lignes d'affichage
├── src/ui.rs         # rendu egui (aucune décision)
├── src/main.rs       # fil de récupération + boucle de l'application
└── tests/            # vue et aller-retour client/serveur
```

## Limites connues

- **Le cockpit n'a pas encore tourné contre un runtime en session réelle** : il
  est testé sur un snapshot de forme réelle et sur un serveur local éphémère.
- Il est **en lecture seule** : pause, reprise et réglages restent sur l'API
  opérateur (`POST /bot-cockpit/operator`), non exposés ici.
- Le thème est sombre uniquement ; pas de réglage d'accessibilité (taille,
  contraste) dans l'interface.
- Il n'est pas construit dans le même crate que le solveur : c'est une crate
  séparée, volontairement (aucune dépendance GUI dans le cœur).
