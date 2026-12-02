# Registre de migration Rust

**Version :** 1.0.0 — 17 novembre 2026
**Source de vérité :** constitution `.specify/memory/constitution.md` §II et §IX.

Ce registre liste les composants du système, leur langage actuel, leur statut de
migration et leur propriétaire. Un composant ne peut pas avoir deux
implémentations de production actives. Toute migration suit le cycle : contrat
et tests de parité → implémentation Rust → bascule derrière un flag → comparaison
sur rejeux → suppression de l'ancien chemin.

## Déjà en Rust

| Composant | Fichier | Statut | Notes |
|---|---|---|---|
| Solveur DCFR HU | `src/solver.rs` | Production | Budget mural, finalisation réservée |
| Solveur MCCFR multiway 3–6 | `src/multiway.rs` | Production | Spec `002` — branché au runtime, backend `multiway_mccfr`, réponses `sampled=true` et `converged=false` |
| Bankroll et risque | `src/bankroll.rs` | Production | Spec `004` — RoR, P(profit), Kelly, bankroll cible, move-up/down, limites de session ; 16 tests contre les formes fermées de `docs/probabilites.md` §2/§6 ; exposé par PyO3, `src/bot/session_manager.py` ne garde que l'horloge et les messages. **Branché au runtime le 2026-12-01 (spec `016`)** : `SessionManager` instancié dans `src/main.py`, alimenté par `RuntimeLoop._sync_session_bankroll` (stack héros + BB résolue) et vérifié par `_check_session_limits` après chaque frame ; `record_hand` alimenté par `TableTracker._save_hand_history`. La « bankroll » suivie est le stack du héros, faute de source de solde de compte |
| Équité et évaluation | `src/equity.rs`, `src/ev.rs` | Production | |
| Arbre et abstraction de mises | `src/action_tree.rs`, `src/bet_size.rs` | Production | |
| Rake dans l'arbre | `src/gto_api.rs`, `src/tree.rs` | Production | C20 |
| MES / exploitabilité | `src/utility.rs` | Production | |
| Validation d'état et porte d'action | `src/state_validation.rs` | Production | Spec `020` — `evaluate_action_gate`, `PokerStateValidator.validate` et sept règles pures du `SanityChecker`. Le Rust renvoie des **codes de motif** ; le Python garde les messages, les contextes, le journal et le callback. Parité prouvée sur 1 193 cas (`tests/fixtures/state_parity_corpus.json`), falsification rejouée (seuil 0,45 → 0,46 → 2 échecs nommés) |
| Resserrement des ranges | `src/range_update.rs` | Production | Spec `019` — combo_strength, classification d'action, resserrement par rue. Parité prouvée sur 1 868 cas (`tests/fixtures/strategy_parity_corpus.json`) ; repli Python conservé et identique, falsifié (modifier un coefficient fait échouer le test) |
| Politique d'action | `src/action_policy.rs` | Production | Spec `019` — normalisation solveur (protection all-in) et sélection GTO/exploitation EV. Parité prouvée sur 108 normalisations + 1 560 sélections ; l'override RL reste en Python (dépend de l'état du `DecisionMaker`) |
| API V2 et bindings | `src/v2_api.rs`, `python_bindings/` | Production | |

## À porter en priorité

| Composant | Langage actuel | Cible | Priorité | Spec | Critère de sortie |
|---|---|---|---|---|---|
| Assemblage d'état et machine à états | `state_resolver.py`, `table_tracker.py` | **Reste en Python** | — | — | Assemblages et machine à états avec lissage et E/S : pas un calcul. La **décision** de validation est en Rust (`state_validation.rs`) |
| Réconciliation de pot et quarantaine de stack | `validate_pot_evolution`, `validate_stack_read` | **Reste en Python** | — | — | Portent un état mutable (`_pot_discrepancy_count`, `_stack_ocr_quarantine_until`) et une horloge ; les porter exige de descendre cet état en Rust, autre chantier |
| Journal de décision structuré | Python | Rust | P1 | `008` | Schéma versionné, corrélation `spot_id` — *schéma versionné et registre de versions livrés côté Python le 20/11/2026 (spec `008`) : bloc `versions` par décision, `KNOWN_SCHEMA_VERSIONS` rend un journal antérieur lisible, `stages_ms` par étage. Le portage Rust n'est pas engagé : la valeur attendue (schéma stable, journal lisible dans le temps) est acquise sans lui.* |
| Post-traitement vision | Python | Rust | P2 | `005`, `007`, `010` | Fusion OCR et machine à états testées ; le format de montants par site est déclaré une seule fois (adaptateur) ; le choix des moteurs est une politique par site (un principal + un fallback), pas un calcul |
| Encodage/validation d'actions plateforme | Python | Rust | P2 | `005` | Contrat par site livré (`site_adapter.py` + `action_limits.py`) ; portage Rust des limites non engagé |
| Cache de spots | Python | **Reste en Python** | — | — | Clé = SHA-256 d'un `json.dumps(sort_keys=True, default=str)` : la reproduire en Rust impose de répliquer le formatage JSON et les arrondis flottants, pour ~20 µs. Risque de parité silencieuse sans gain mesurable |

## À garder en Python

| Composant | Raison |
|---|---|
| Injection d'entrées (souris, clavier) | Couche Windows et pilotes (SendInput, Interception), plus un protocole binaire vers un microcontrôleur (série/UDP) : c'est de l'E/S et du transport, pas un calcul. Reste en Python par construction (spec `021`) ; aucun calcul chaud n'y est dupliqué |
| Capture DXcam/WGC | API Windows, bindings natifs |
| Inférence YOLO/ONNX | Écosystème Python, GPU |
| Entraînement des modèles | Recherche, notebooks |
| Moteurs OCR (rapidocr/tesseract) | Dépendances lourdes, interfaces Python ; le catalogue est réduit à une politique par site — un principal + au plus un fallback (spec `010`), la règle restant une table, pas un calcul |
| API HTTP/asyncio | Intégration et observabilité |
| Estimateurs de winrate (AIVAT/MIVAT, puissance statistique) | Outillage d'évaluation hors boucle de décision : consomme des résultats et des contrôles déjà collectés (spec `011`). Aucun calcul chaud ajouté — l'équité reste en Rust (`src/equity.rs`) et n'est pas dupliquée |
| Contrats V2 partagés (`src/contracts/v2_contracts.py`) | Base de production unique depuis le 19/11/2026 (déplacé depuis `poker/decisionmaker/`) ; importé par le runtime, `research/` et le laboratoire ; aucune dépendance sortante |
| Interface opérateur | Itération rapide |
| Scripts de recherche | Reproductibilité scientifique |

## Règles

1. Toute nouvelle fonctionnalité chaude commence par une question de portage :
   peut-elle vivre en Rust sans bloquer la recherche ?
2. Un composant Python dans la boucle de décision doit avoir un budget de
   latence mesuré et une justification écrite.
3. Une migration sans test de parité n'est pas terminée.
4. Le registre est mis à jour dans la même pull request que le changement de
   comportement.
