# Poker Master

Système d'aide à la décision au poker Texas Hold'em, pour un opérateur unique, exécuté localement. Le projet vise des décisions **mesurables, reproductibles et sûres** à une latence compatible avec le jeu réel — pas à « battre » un adversaire donné.

Ce dépôt contient trois pièces et un ensemble d'outils de recherche :

| Dossier | Rôle | Statut |
|---|---|---|
| `src/` | Le runtime : capture → état → décision → action, et le cœur de calcul en Rust | **Canonique** |
| `gto_server/` | Le solveur exposé en HTTP sur `127.0.0.1:8765` | Optionnel |
| `website/` | Frontend Vite/React | Optionnel |
| `cockpit/` | **Cockpit opérateur natif en Rust** (egui) : supervision en direct, lecture seule | Optionnel |
| `poker/` | Bot V1 historique (GUI Qt, OCR) | **Archivé**, compatibilité seulement |

L'OCR de `poker/` est remplacé dans `src/` par un pipeline hybride YOLO + RapidOCR. `poker/` est exclu du lint et des seuils de couverture (ADR-001).

## Ce qui vit où

La constitution (`.specify/memory/constitution.md`) sépare deux natures de code :

- **Rust** — le calcul chaud et déterministe : solveur DCFR et multiway, équité, EV, MES, bankroll, porte d'action, resserrement des ranges, politique d'action. Chaque module porté a un **test de parité** contre une référence Python figée, et un repli Python identique.
- **Python** — la perception, le transport et l'orchestration : capture Windows, YOLO, OCR, machine à états, API HTTP, interface.

Le détail de la frontière, le flux de décision et les contrats entre couches sont dans **[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md)**. La répartition ligne à ligne est dans **[`docs/rust-migration-ledger.md`](docs/rust-migration-ledger.md)**.

## Démarrage

Prérequis : **Python 3.11** (le projet n'accepte pas 3.12), Rust stable, Node 20+ si vous voulez le site, et les *Microsoft Visual C++ Build Tools*.

```powershell
pip install uv
uv sync --extra dev
.\.venv\Scripts\Activate.ps1

python .\main.py            # lance le bot
```

Le solveur natif (PyO3) est construit par `uv sync` via `maturin`. Sans lui, le runtime démarre quand même : chaque calcul porté retombe sur son repli Python, à comportement identique.

Pour lancer le solveur comme service séparé :

```powershell
cargo run --release --manifest-path .\gto_server\Cargo.toml
Invoke-WebRequest http://127.0.0.1:8765/health   # attendu : gto_server OK
```

Raccourcis Windows : `.\lancer.cmd`, `.\start_direct.ps1`, `.\start_vbox.ps1 -VmName w10`. Bundle autonome : `.\build_portable.ps1`.

Cockpit natif (surveillance en direct, sans webview) :

```powershell
.\lancer_cockpit.cmd
# ou : cargo run --release --manifest-path .\cockpit\Cargo.toml
```

Il lit `/runtime-snapshot` sur `127.0.0.1:8005` et refuse toute adresse non locale. Voir [`cockpit/README.md`](cockpit/README.md).

## Tests et portes de qualité

```bash
pytest -q -m "not integration"     # 6 500+ tests, sans service externe
ruff check src tests scripts poker/tools
cargo test --release --features zstd
cargo clippy --release -- -D warnings
cargo fmt --all --check

# Cockpit natif (crate séparée)
cargo test  --manifest-path cockpit/Cargo.toml
cargo clippy --manifest-path cockpit/Cargo.toml --all-targets -- -D warnings
```

Les marqueurs `integration`, `postgres`, `hil` et `live` excluent ce qui exige un service, une base, une carte RP2040 ou une session de jeu réelle.

La CI (`.github/workflows/`) fait respecter quatre portes au-delà des tests :

| Porte | Ce qu'elle bloque |
|---|---|
| Couverture | Baisse sous 52 % au global, ou sous 80 % sur `src/` seul |
| Performance | Zéro repli produit, backend multiway présent ; latence informative hors machine de référence |
| Exploitabilité | Régression au-delà de 10 % à itérations fixées, comparée à une baseline versionnée |
| Audit | `pip-audit` et `cargo audit -D warnings` sur les trois lockfiles, plus un SBOM CycloneDX |

## Configuration

`config.json` (suivi) ne contient que des placeholders ; les secrets vivent dans l'environnement ou `config.local.json` (ignoré). `config.example.json` documente chaque clé. Réglages les plus utiles :

| Variable | Rôle |
|---|---|
| `POKER_ACTIVE_SITE` | Salle visée (`pokerstars`, `winamax`) |
| `POKER_GTO_SERVER_URL` | URL du solveur HTTP |
| `POKER_GPU_PROFILE` / `POKER_VRAM_CAP` | Profil matériel forcé, plafond VRAM |
| `POKER_PREFLOP_MODE` | `precomputed` (défaut) ou `live` |
| `POKER_DISCOUNT_SCHEDULE` | `dcfr` (défaut), `hs_dcfr_30`, `hs_dcfr_15` |
| `POKER_ENABLE_RL` | Active ou coupe la pile RL |

## Limites connues

- **Les mises réelles sont désactivées par défaut** et exigent une configuration explicite. Le mode supervisé est prévu pour cela.
- **La convergence GTO dépend du budget.** À 800 ms sur un flop à froid, deux itérations DCFR seulement : l'exploitabilité rapportée dépasse la cible 0,5 et la non-convergence est étiquetée comme telle. Un blueprint pré-calculé est la voie pour la réduire.
- **Le multiway 3–6 est échantillonné** (MCCFR) : réponses `sampled=true`, `converged=false`, et 4-way ou plus dans un état non supporté retombe en repli explicite.
- **La précision de vision par site n'est pas mesurée** : aucun jeu de captures réelles n'est versionné.
- **Le cache de spots et le journal de décision sont en Python** — choix argumenté au registre, pas un oubli.
- **Le firmware de la carte n'a jamais tourné sur un RP2040** : il est vérifié par cohérence de protocole, pas en HIL.

## Documentation

| Document | Contenu |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Frontières, flux de décision, contrats |
| [`cockpit/README.md`](cockpit/README.md) | Cockpit natif : ce qu'il affiche, comment le lancer, ses limites |
| [`docs/ETAT_DES_LIEUX.md`](docs/ETAT_DES_LIEUX.md) | Où en est le projet, chiffres et commandes |
| [`docs/rust-migration-ledger.md`](docs/rust-migration-ledger.md) | Ce qui est en Rust, ce qui reste en Python et pourquoi |
| [`docs/AUDIT_COMPLET_2026-11-17.md`](docs/AUDIT_COMPLET_2026-11-17.md) | Audit par domaine, constats F-01 à F-21 |
| [`docs/etudes.md`](docs/etudes.md) | Fiches C01–C27 : la base scientifique citée par le code |
| [`docs/esperance.md`](docs/esperance.md), [`docs/probabilites.md`](docs/probabilites.md) | EV, risque de ruine, tables vérifiées par tests |
| [`specs/`](specs/) | Specs SpecKit, avec statut et preuves |
| [`docs/plans/`](docs/plans/README.md) | Plans d'architecture versionnés |
| [`docs/PORTABLE.md`](docs/PORTABLE.md) | Bundle Windows autonome : ce qu'il embarque, ses limites |
| [`CONTRIBUTING.md`](CONTRIBUTING.md) | Installation, commandes, marqueurs de test, style |
| [`CHANGES.md`](CHANGES.md) | Ruptures d'API du crate solveur |

## Licence et composants tiers

Le code est distribué sous **AGPL-3.0-only**. Toute mise à disposition du logiciel modifié via un réseau déclenche l'obligation de fournir le code source correspondant (§13).

Le solveur Rust est un fork de [`b-inary/postflop-solver`](https://github.com/b-inary/postflop-solver) (AGPL-3.0). Dépendances et oracles conservent leurs licences : PokerKit (MIT), `phevaluator` / `pokersolver` / `poker_evaluator` (MIT), OpenSpiel (Apache-2.0) ; TexasSolver, desktop-postflop et wasm-postflop sont des références de comparaison non liées au binaire.

**Ne pas distribuer `dataset/runtime_failures/`** : captures de tables tierces et pseudos de joueurs (voir [`docs/PRIVACY_REVIEW_runtime_failures_2026-11-14.md`](docs/PRIVACY_REVIEW_runtime_failures_2026-11-14.md)).

## Conformité

L'automatisation doit respecter les conditions d'utilisation des plateformes et les lois applicables. Le projet exclut explicitement toute dissimulation, tout masquage de processus ou de pilote, et tout contournement d'anti-cheat ; `tests/test_firmware_protocol_sync.py` échoue si l'un de ces motifs apparaît dans le firmware. Voir [`SECURITY.md`](SECURITY.md) et [`docs/architecture-decisions/`](docs/architecture-decisions/).
