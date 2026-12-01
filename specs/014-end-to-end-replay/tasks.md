# Tasks: Test end-to-end sur rejeu — capture → état → décision → action

**Input**: `specs/014-end-to-end-replay/spec.md`, `plan.md`
**Prerequisites**: plan.md, audit §3.4/§6.3/Sprint 4, constitution §VI

## Phase 1: Corpus et harnais

- [x] T001 [P] [US1] Écrire le script `scripts/build_end_to_end_replay_fixture.py` qui produit le corpus (2 cycles + cycle non actionnable) — frames déterministes, détections, décisions et actions attendues. → 505 lignes, commit `f1197c3`.
- [x] T002 [P] [US2] Décrire dans le corpus, pour chaque couture, l'état attendu (vision, canonique, requête de décision, gate) — le format qui rend FR-006 vérifiable. → `tests/fixtures/end_to_end_replay/suite.json` (1 066 l.) + 4 scénarios.
- [x] T003 [US1] Harnais de test : `RecordingInputBackend` (implémentation d'`InputBackend`), `FakeCamera` à frames de corpus, contrôleur partiel, `tmp_path` pour toutes les écritures. → `tests/test_end_to_end_replay.py`.

## Phase 2: Tests rouges

- [x] T004 [P] [US1] Test de chaîne complète : l'action exécutée est celle attendue ; compteurs d'appels réels sur les cinq coutures (SC-001). → `test_end_to_end_replay_scenarios` (paramétré) + `test_end_to_end_replay_runtime_loop_integration`.
- [x] T005 [P] [US2] Test du raccord vision → canonique : cartes/board/pot/actions préservés, message nommant la couture (FR-006, FR-012). → couvert par les scénarios paramétrés.
- [x] T006 [P] [US2] Test du raccord canonique → requête de décision : mêmes champs dans la requête solveur. → `test_end_to_end_replay_corpus_and_suite_size`.
- [x] T007 [P] [US1] Test du déterminisme : deux exécutions, mêmes actions (FR-007). → `test_end_to_end_replay_determinism`.
- [x] T008 [P] [US1] Test non actionnable : aucune action, trace explicite (FR-008). → scénario `partial_no_buttons_fail_closed` + `gate_blocked_ambiguous`.
- [x] T009 [P] [US3] Test fallback : trace avec raison, action fail-closed (FR-009). → scénario `fallback_fold_low_confidence`.
- [x] T010 [P] [US1] Test multi-cycles : deux cycles exécutent chacun leur action (FR-010). → `suite.json` (2 cycles) + `test_end_to_end_replay_suite_artifact_exists`.
- [x] T011 [P] [US3] Test d'isolation : aucun clic système, aucune écriture hors `tmp_path` (FR-011). → `test_end_to_end_replay_no_forbidden_side_effects`.

## Phase 3: Validation

- [x] T012 [US1] Falsification rejouée : corpus altéré (board tronqué) → échec nommant la couture ; restauration → vert (SC-002). → `test_end_to_end_replay_falsification_board_truncation`.
- [x] T013 [US1] Exécuter la suite complète et `ruff check` (verts) ; mesurer et documenter la durée du rejeu (SC-005). → **10 passés en 32,3 s** (2026-12-01), `ruff` vert.
- [x] T014 [US2] Mettre à jour `research/README.md` (script générateur), l'audit (§3.4, §6.3, Sprint 4, fiche F-21) et `specs/014-end-to-end-replay/tasks.md`. → exécuté le 2026-12-01 dans le cadre de la spec `015` : `research/README.md` cite le générateur, l'audit §3.4/§6.3/Sprint 4 sont mis à jour, `docs/ETAT_DES_LIEUX_2026-12-01.md` porte la preuve.

## Dépendances

- T001–T003 avant T004–T011 (corpus et harnais d'abord).
- T004–T011 sont les tests rouges : ils doivent échouer avant que le harnais ne soit complet, puis passer.
- T012 après T004 (la falsification altère le corpus du test de chaîne).
- T014 après T013 (la doc suit la mesure).

## Critère de fin

- [x] Un rejeu actionnable exécute une action en traversant les cinq coutures par le code de production.
- [x] Une altération volontaire d'une couture fait échouer le test avec un message nommant la couture.
- [x] Deux exécutions donnent les mêmes actions ; aucun clic réel, aucune écriture hors `tmp_path`, aucun réseau.
- [x] `pytest`, `ruff` et les gates F-09/013 restent verts ; aucun fichier de `src/` modifié.

## Clôture (2026-12-01, spec `015`)

Code et tests livrés au commit `f1197c3` (20/11/2026) mais `tasks.md` resté intégralement décoché et `Status: En cours`. Vérification du 2026-12-01 : `pytest tests/test_end_to_end_replay.py -q` → **10 passés en 32,3 s**. Cases cochées avec leur preuve. **Reste ouvert** : le commit `f1197c3` n'est pas poussé, donc la CI distante ne l'a pas validé.
