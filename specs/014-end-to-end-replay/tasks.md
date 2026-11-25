# Tasks: Test end-to-end sur rejeu — capture → état → décision → action

**Input**: `specs/014-end-to-end-replay/spec.md`, `plan.md`
**Prerequisites**: plan.md, audit §3.4/§6.3/Sprint 4, constitution §VI

## Phase 1: Corpus et harnais

- [ ] T001 [P] [US1] Écrire le script `scripts/build_end_to_end_replay_fixture.py` qui produit le corpus (2 cycles + cycle non actionnable) — frames déterministes, détections, décisions et actions attendues.
- [ ] T002 [P] [US2] Décrire dans le corpus, pour chaque couture, l'état attendu (vision, canonique, requête de décision, gate) — le format qui rend FR-006 vérifiable.
- [ ] T003 [US1] Harnais de test : `RecordingInputBackend` (implémentation d'`InputBackend`), `FakeCamera` à frames de corpus, contrôleur partiel, `tmp_path` pour toutes les écritures.

## Phase 2: Tests rouges

- [ ] T004 [P] [US1] Test de chaîne complète : l'action exécutée est celle attendue ; compteurs d'appels réels sur les cinq coutures (SC-001).
- [ ] T005 [P] [US2] Test du raccord vision → canonique : cartes/board/pot/actions préservés, message nommant la couture (FR-006, FR-012).
- [ ] T006 [P] [US2] Test du raccord canonique → requête de décision : mêmes champs dans la requête solveur.
- [ ] T007 [P] [US1] Test du déterminisme : deux exécutions, mêmes actions (FR-007).
- [ ] T008 [P] [US1] Test non actionnable : aucune action, trace explicite (FR-008).
- [ ] T009 [P] [US3] Test fallback : trace avec raison, action fail-closed (FR-009).
- [ ] T010 [P] [US1] Test multi-cycles : deux cycles exécutent chacun leur action (FR-010).
- [ ] T011 [P] [US3] Test d'isolation : aucun clic système, aucune écriture hors `tmp_path` (FR-011).

## Phase 3: Validation

- [ ] T012 [US1] Falsification rejouée : corpus altéré (board tronqué) → échec nommant la couture ; restauration → vert (SC-002).
- [ ] T013 [US1] Exécuter la suite complète et `ruff check` (verts) ; mesurer et documenter la durée du rejeu (SC-005).
- [ ] T014 [US2] Mettre à jour `research/README.md` (script générateur), l'audit (§3.4, §6.3, Sprint 4, fiche F-21) et `specs/014-end-to-end-replay/tasks.md`.

## Dépendances

- T001–T003 avant T004–T011 (corpus et harnais d'abord).
- T004–T011 sont les tests rouges : ils doivent échouer avant que le harnais ne soit complet, puis passer.
- T012 après T004 (la falsification altère le corpus du test de chaîne).
- T014 après T013 (la doc suit la mesure).

## Critère de fin

- [ ] Un rejeu actionnable exécute une action en traversant les cinq coutures par le code de production.
- [ ] Une altération volontaire d'une couture fait échouer le test avec un message nommant la couture.
- [ ] Deux exécutions donnent les mêmes actions ; aucun clic réel, aucune écriture hors `tmp_path`, aucun réseau.
- [ ] `pytest`, `ruff` et les gates F-09/013 restent verts ; aucun fichier de `src/` modifié.
