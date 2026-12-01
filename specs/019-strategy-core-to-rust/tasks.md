# Tasks: Porter en Rust les calculs stratégiques bornés

**Input**: `specs/019-strategy-core-to-rust/spec.md`, `plan.md`
**Prerequisites**: plan.md, spec.md, registre de migration, constitution §II/§IX

## Phase 1: Corpus de parité (avant tout code Rust)

- [x] T001 [P] [US1] Écrire `scripts/build_strategy_parity_corpus.py` : génère des cas (`base_range`, `action_history`, `street`, `board_texture`, `min_weight`, `board_tightening`) et leurs sorties attendues depuis le Python actuel.
- [x] T002 [P] [US2] Ajouter au corpus les cas de politique d'action : `action_name`, `legal_actions`, `ev_by_action`, `structured_profile`, `rl_action_name`, et l'action + source attendues.
- [x] T003 [P] Figer le corpus dans `tests/fixtures/strategy_parity_corpus.json` et vérifier qu'il couvre les cas limites de la spec (range vide, suffixe `+`, action inconnue, `street` nul, `min_weight` > 1).
- [x] T004 [US1] Écrire `tests/test_strategy_parity.py` (rouge) : il compare le natif au corpus **et** le repli Python au corpus, et échoue sur toute divergence de chaîne.

## Phase 2: Portage Rust

- [x] T005 [US1] `src/range_update.rs` : `combo_strength`, `expand_range_items`, `classify_action`, `update_range` — coefficients identiques au Python.
- [x] T006 [US1] Tests Rust de `range_update` : chaque coefficient et chaque branche (agressif, passif, faible-passif, avenue par rue, texture sèche, repli non vide).
- [x] T007 [US2] `src/action_policy.rs` : `normalize_action` (protection `allin_*`) et `select_action` (ordre RL → GTO → exploit EV), avec la constante `deviation_cap < 0.08`.
- [x] T008 [US2] Tests Rust de `action_policy` : `allin_50` + `ALL_IN` légal, gain EV sous le seuil, `deviation_cap` bas, action illégale → repli.
- [x] T009 Exposer les deux modules : `src/lib.rs` (déclaration + réexports) et `python_bindings/src/lib.rs` (trois `#[pyfunction]` : `strategy_update_range`, `strategy_normalize_action`, `strategy_select_action`).

## Phase 3: Bascule du Python vers le natif

- [x] T010 [US1] `src/bot/range_updater.py` : tenter le natif, repli Python identique sinon.
- [x] T011 [US1] `src/bot/decision_maker.py` : `_normalize_solver_action` et `_select_exploit_action` délèguent au natif, repli Python identique.
- [x] T012 [P] [US3] Vérifier que `research/` et les scripts qui appellent `range_updater` bénéficient du même chemin sans import spécial.

## Phase 4: Validation

- [x] T013 Test de parité vert : 0 divergence Rust ↔ Python ↔ corpus, natif et repli.
- [x] T014 Falsification : modifier `_AGGRESSIVE_WEIGHTS["weak"]` dans le Rust, le test de parité doit échouer et nommer le cas ; restaurer.
- [x] T015 `pytest -q -m "not integration"` complet vert, sans modification des tests existants.
- [x] T016 `cargo test --lib`, `cargo clippy -- -D warnings`, `cargo fmt --check` verts.
- [x] T017 `ruff check src tests scripts poker/tools` vert.
- [x] T018 `docs/rust-migration-ledger.md` : `range_update` et `action_policy` en « Déjà en Rust » ; état canonique/vision/clé de cache documentés comme restant en Python, avec la raison.
- [x] T019 Mettre à jour `docs/AUDIT_COMPLET_2026-11-17.md` (tableau §9 et §7) et l'état des lieux.
- [x] T020 Commit et push ; CI verte sur le commit poussé.

## Dépendances

- T001–T004 avant T005 : le corpus est la définition de la parité, il précède le portage.
- T005 avant T009 : le module doit exister pour être déclaré.
- T009 avant T010–T011 : sans binding, le Python n'a rien à appeler.
- T010–T011 avant T013 : la parité compare le chemin basculé.
- T014 après T013, T015–T020 après l'implémentation.

## Critère de fin

- [x] 100 % du corpus identique (Rust, natif actif et repli Python désactivé).
- [x] Le test de parité échoue sur une modification unilatérale d'un coefficient.
- [x] Aucun test existant modifié ; suite complète verte.
- [x] Le registre de migration ne présente plus ces deux composants comme « à porter ».
- [x] CI verte sur le commit poussé.
