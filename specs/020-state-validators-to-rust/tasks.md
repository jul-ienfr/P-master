# Tasks: Validateurs d'état et porte d'action en Rust

**Input**: `specs/020-state-validators-to-rust/spec.md`, `plan.md`

## Phase 1: Refactor Python neutre (avant toute ligne de Rust)

- [x] T001 `src/bot/sanity_checker.py` : extraire la décision de `evaluate_action_gate` dans `_gate_python(...)` qui renvoie `(allowed, status, codes)` ; la méthode publique construit les `GateReason` depuis les codes (messages et contextes inchangés).
- [x] T002 `src/bot/sanity_checker.py` : renommer les sept règles pures en `_*_python` (référence), les méthodes publiques ne faisant que déléguer.
- [x] T003 `src/runtime/poker_state_validator.py` : extraire `_validate_python(state)` renvoyant `(state_label, reasons)`.
- [x] T004 `pytest tests/test_sanity_checker.py tests/test_sanity_checker_full.py tests/test_state_validator*.py -q` : vert **avant** le portage (preuve que le refactor est neutre).

## Phase 2: Corpus de parité

- [x] T005 Écrire `scripts/build_state_parity_corpus.py` : cas de porte (action, montant, cartes, board, pot, street, actions légales, in_hand, confiance, coordonnées), cas de validation d'état, cas des sept règles. Générer depuis les méthodes `_*_python` uniquement.
- [x] T006 Figer `tests/fixtures/state_parity_corpus.json` et vérifier la couverture des cas limites de la spec.
- [x] T007 Écrire `tests/test_state_parity.py` (rouge) : compare le natif au corpus **et** le repli au corpus.

## Phase 3: Portage Rust

- [x] T008 `src/state_validation.rs` : `validate_state` et `evaluate_action_gate` (codes, statut, verdict).
- [x] T009 `src/state_validation.rs` : les sept règles pures.
- [x] T010 Tests Rust de `state_validation` : chaque motif de la porte, chaque classe de validation, chaque règle.
- [x] T011 Déclarer le module (`src/lib.rs`) et exposer les fonctions PyO3 (`python_bindings/src/lib.rs`).

## Phase 4: Bascule et validation

- [x] T012 Brancher les délégations Python (natif d'abord, repli sinon).
- [x] T013 Parité verte : natif et repli, 0 divergence.
- [x] T014 Falsification : seuil de confiance 0,45 → 0,46 dans le Rust, le test doit échouer et nommer le cas ; restaurer.
- [x] T015 `pytest -q -m "not integration"` complet vert, sans modification des tests existants.
- [x] T016 `cargo test --lib`, `cargo clippy -- -D warnings`, `cargo fmt --check` (racine **et** `python_bindings/`), `ruff check` verts.
- [x] T017 `docs/rust-migration-ledger.md` : porte, validateur et règles en « Déjà en Rust » ; `validate_pot_evolution`, `validate_stack_read`, `state_resolver`, `table_tracker` documentés comme restant en Python, avec la raison.
- [x] T018 Mettre à jour l'audit et l'état des lieux.
- [x] T019 Commit et push ; CI verte sur le commit poussé.

## Critère de fin

- [x] 100 % du corpus identique (natif et repli).
- [x] Le test de parité échoue sur une modification unilatérale d'un seuil.
- [x] Aucun test existant modifié ; suite complète verte.
- [x] Le registre ne présente plus la porte ni le validateur comme « à porter ».
- [x] CI verte sur le commit poussé.
