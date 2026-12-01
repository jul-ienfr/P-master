# Tasks: Vérité documentaire — aligner specs, plans et code

**Input**: `specs/015-documentation-truth/spec.md`, `plan.md`
**Prerequisites**: plan.md, audit du 2026-12-01, constitution §IX

## Phase 1: Mesure de référence

- [x] T001 [US3] Mesurer les tests Python hors intégration : **1 447 passés, 4 ignorés** (`pytest -q -m "not integration"`).
- [x] T002 [US3] Mesurer le test intégration WGC : **1 échec local** (`test_wgc_real_smoke_local`, aucune fenêtre VS Code capturable) — dépendance à la session graphique, pas régression produit.
- [x] T003 [US3] Mesurer les tests Rust : **82 passés, 4 ignorés** (`cargo test --lib`).
- [x] T004 [US3] Mesurer la couverture : **58 % global, 84 % sur `src/`** (`pytest --cov`, `coverage report --include="src/*"`).
- [x] T005 [US3] Exécuter les gates : exploitabilité **OK** (écarts nuls), performance **OK** (0 fallback, backends `native_solver` + `multiway_mccfr`).
- [x] T006 [US3] Exécuter `ruff check src tests scripts poker/tools` : **vert**.

## Phase 2: Statuts de spec

- [x] T007 [US1] `005-vision-multi-site` : `En cours` → **Livrée (20/11/2026)**, preuve `tasks.md` 33/33 + `src/vision/site_adapter.py`.
- [x] T008 [US1] `008-observability-slo` : `En cours` → **Livrée (20/11/2026)**, critères de fin cochés après vérification (`tests/test_stage_timing.py`, `tests/test_slo_evaluation.py`, `tests/test_decision_log.py` : 37 verts).
- [x] T009 [US1] `010-vision-ocr-policy` : `En cours` → **Livrée (20/11/2026)**, preuve `tasks.md` 31/31 + `src/vision/ocr_policy.py`.
- [x] T010 [US1] `012-cfr-hyperparameter-schedules` : `Draft` → **Livrée (20/11/2026)**, preuve `research/results/cfr_schedule_benchmark.json` daté.
- [x] T011 [US1] `013-exploitability-gate` : `En cours` → **Livrée (20/11/2026)**, preuve gate vert local + CI `44790480415`.
- [x] T012 [US1] `014-end-to-end-replay` : `En cours` → **Livrée (20/11/2026, commit `f1197c3` non poussé)** ; `tasks.md` coché avec preuves, T014 (doc) exécutée ici.
- [x] T013 [US1] `000-programme-v1` : `Draft` → **Cadre** (document de programme, pas une implémentation).

## Phase 3: Affirmations de câblage

- [x] T014 [US2] Vérifier le branchement de `SessionManager` : **aucun importateur dans `src/`** (grep). Corriger F-07, l'audit §3.5 et le registre de migration : moteur livré, branchement runtime **non fait**.
- [x] T015 [US2] Vérifier les autres affirmations « branché » des specs livrées : `go_live_gate` ← `operator_snapshot.py:353`, `strategy_metrics_from_artifacts` ← idem, multiway ← `decision_maker.py:791`, preflop dual-mode ← `main.py:304` (`configure_preflop`) — toutes confirmées.
- [x] T016 [US2] Vérifier que la boucle de décision n'applique aucune limite de session (grep `stop_loss|max_session_hours|max_hands_per_day` → seulement `session_manager.py`/`bankroll.py`).

## Phase 4: Programme, README, registre

- [x] T017 [US1] Audit §9 : retirer `003-scientific-validity` (dossier absent), ajouter `012` et `014`, distinguer « backlog sans spec » de « spec écrite ».
- [x] T018 [US1] Corriger les renvois à `spec 003` dans `001`, `002`, `004` (renvoyer à `011`).
- [x] T019 [US1] README : retirer « Qt et TensorFlow » (absents de `pyproject.toml`), corriger « multi-way non géré » (MCCFR 3–6, spec `002`), corriger la liste des profils de table.
- [x] T020 [US2] `docs/rust-migration-ledger.md` : distinguer moteur livré / branchement non fait sur la ligne bankroll.

## Phase 5: Plans hors dépôt et état des lieux

- [x] T021 [US4] Créer `docs/PLANS_REGISTRY.md` : statut vérifié des six plans `.kilo/plans/*.md` et cible SpecKit.
- [x] T022 [US3] Créer `docs/ETAT_DES_LIEUX_2026-12-01.md` : statut par spec, chiffres + commandes, écarts, restes ouverts, non vérifié.
- [x] T023 [US3] Lier l'état des lieux depuis `README.md` et depuis le tableau du programme (audit §9).

## Phase 6: Validation

- [x] T024 Re-vérifier chaque statut par sa commande de preuve (Phase 1).
- [x] T025 Re-vérifier chaque « branché » par grep d'importateur (Phase 3).
- [x] T026 `pytest -q -m "not integration"` vert ; `ruff` vert ; `cargo test --lib` vert.
- [x] T027 `git diff --stat` : aucun fichier de `src/` modifié.

## Dépendances

- T001–T006 avant tout statut : un statut sans mesure serait une nouvelle affirmation non étayée.
- T014 avant T020 (le constat précède le registre).
- T017–T019 après T007–T012 (le tableau cite les statuts corrigés).
- T021–T022 après T017–T020 (l'état des lieux agrège les corrections).
- T024–T027 après tout le reste.

## Critère de fin

- [x] 100 % des specs présentes portent un statut conforme au code, vérifié une par une.
- [x] Zéro affirmation « branché » sans importateur : `SessionManager` est documenté comme non branché.
- [x] Zéro spec fantôme dans le tableau du programme.
- [x] Zéro dépendance citée dans le README et absente de `pyproject.toml`.
- [x] L'état des lieux est daté et chaque chiffre porte sa commande.
- [x] `pytest`, `ruff`, `cargo test` verts ; aucun fichier de `src/` modifié.
