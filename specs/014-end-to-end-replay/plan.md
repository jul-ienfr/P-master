# Implementation Plan: Test end-to-end sur rejeu — capture → état → décision → action

**Branch**: `014-end-to-end-replay` | **Date**: 2026-11-20 | **Spec**: `specs/014-end-to-end-replay/spec.md`

## Summary

Combler le trou nommé trois fois par l'audit (§3.4, §6.3, Sprint 4) : un test qui traverse la **boucle de production réelle** d'une frame jusqu'à l'action exécutée, en vérifiant le **raccord des formats** à chaque couture. Seuls les bords non déterministes sont doublés (détecteur/OCR au niveau image, solveur au niveau source de décision) ; l'orchestration, la conversion, le gate flow et l'exécution sont réels, avec un backend d'entrée de test qui capture les clics sans toucher au bureau. Aucun changement du code de production : le crochet `InputBackend` et le motif de double vision existent déjà.

## Technical Context

**Language/Version**: Python 3.11 (test uniquement)
**Primary Dependencies**: aucune nouvelle — `RuntimeLoop`, `FramePipeline`, `DecisionMaker`, `ActionController` et `InputBackend` existants
**Storage**: corpus versionné `tests/fixtures/end_to_end_replay_*.json` + un script générateur daté
**Testing**: `pytest`, chemin séquentiel (`POKER_SERIAL_DECISION`), aucun service externe, aucun réseau, aucun solveur natif
**Target Platform**: Windows en exécution, Windows en CI (runner `windows-latest`)
**Project Type**: test d'intégration + corpus de rejeu
**Performance Goals**: le rejeu complet en moins de 10 s (aucun solveur natif, aucun appel réseau)
**Constraints**: zéro clic réel (backend injecté), zéro écriture hors `tmp_path`, déterminisme du chemin
**Scale/Scope**: 1 corpus (≥ 2 cycles), 1 fichier de test (≥ 8 tests), 0 modification de production

## Constitution Check

| Principe | Vérification |
|---|---|
| I. Vérité scientifique | Le test ne produit aucune métrique stratégique ; il vérifie la chaîne, pas la qualité de la stratégie (déjà couverte par les specs 001/011/013) |
| II. Rust-first | Aucun calcul déplacé ni dupliqué ; le solveur reste derrière son contrat, doublé comme dans tous les tests de décision existants |
| III. Latence et reproductibilité | Le test est déterministe (FR-007) ; aucune mesure de latence n'y est comparée (le gate F-09 et le gate 013 restent seuls juges) |
| IV. Fail-closed | US3 vérifie que le repli est tracé et que l'action par défaut est la moins engageante, sur la chaîne entière |
| V. Modularité | Le test consomme les contrats publics des domaines (vision → état → stratégie → plateforme) et vérifie précisément que ces contrats s'enchaînent |
| VI. Test-first et validation empirique | C'est l'application directe de la clause « test d'intégration sur un état réel rejoué » ; aucun double pour les maillons déterministes, doubles uniquement pour les bords non déterministes (solveur, OCR) |
| VIII. Observabilité | FR-012 (message nommant la couture) rend un échec localisable, pas générique |
| IX. Source unique | Le corpus est produit par un script versionné, jamais à la main |

**Verdict :** conforme. Aucune dérogation nécessaire.

## Approche

### 1. Corpus de rejeu (`tests/fixtures/end_to_end_replay_*.json`)

Produit par un script daté (`scripts/build_end_to_end_replay_fixture.py`) qui décrit **deux cycles** :

- **cycle 1 (flop actionnable)** : frame déterministe (motif reproductible), détection associée (cartes héros `Ah Kd`, board `Jc 7s 2d`, pot 6,0, stacks, boutons `fold_button`/`check_button`/`bet_button`), décision attendue (solveur double : `CHECK`, `source="fixture_solver"`), action attendue (`CHECK` sur les coordonnées du bouton check).
- **cycle 2 (turn, transition)** : la frame suivante montre le turn (`2c`), mêmes cartes héros, boutons différents — vérifie que la chaîne fonctionne en **transition** de rue, pas seulement à froid (FR-010).
- **cycle non actionnable** (annexe) : frame sans cartes héros ni boutons → aucune action, état tracé (FR-008).

Le corpus porte, pour chaque couture, l'état attendu : ce que la vision produit, ce que la conversion doit préserver, ce que la requête de décision doit porter, ce que le gate doit voir.

### 2. Test (`tests/test_end_to_end_replay.py`)

Construction :

- `RuntimeLoop(controller)` réel avec un `controller` `SuperBotController` **partiel** (mêmes champs que les tests existants de la boucle) : la boucle, le frame pipeline, le résolveur d'état, le gate flow et l'exécution sont réels ;
- `camera` de test : sert les frames du corpus puis arrête la boucle (`is_running=False`) — motif existant de `FakeCamera` ;
- détecteur double : `analyze_frame` retourne la détection du corpus (motif de `tests/test_frame_pipeline.py`) ; OCR doublé au même niveau ;
- `DecisionMaker` réel avec `FakeSolver` (motif de `tests/test_decision_maker.py`) — déterministe ;
- `ActionController` réel avec `RecordingInputBackend` (implémentation de `InputBackend` qui enregistre `move_to`/`press`/`release`) — aucun clic système ;
- toutes les écritures dans `tmp_path` (`runtime_history_store`, journal de décision).

Vérifications (≥ 8 tests) :

1. **chaîne complète** : l'action exécutée est `CHECK` sur les coordonnées attendues ; compteurs d'appels réels sur `_process_frame`, `_convert_state_for_tracker`, `_run_decision_gate_flow` (instrumentation par enveloppe, pas par stub — SC-001) ;
2. **raccord vision → canonique** : cartes héros, board, pot, actions légales préservés (FR-006) ;
3. **raccord canonique → requête de décision** : la requête reçue par le solveur porte les mêmes cartes/board/pot/actions — échec nommé si un champ est vide ou renommé ;
4. **raccord décision → gate → exécution** : l'action décidée est légale et les coordonnées exécutées sont celles de la table de coordonnées ;
5. **déterminisme** : deux exécutions, mêmes actions (FR-007) ;
6. **non actionnable** : aucune action, trace explicite (FR-008) ;
7. **fallback** : décision en fallback → trace avec raison, action fail-closed (FR-009) ;
8. **multi-cycles** : deux frames enchaînées, les deux cycles exécutent leur action (FR-010) ;
9. **message nommant la couture** (FR-012) : vérifié par falsification (SC-002) — le test de falsification altère le corpus (board tronqué) et attend l'échec nommé.

### 3. Falsification (SC-002)

Une variante du corpus avec un board tronqué à la conversion doit faire échouer le test avec un message nommant la couture. La falsification est **rejouée** dans le processus de développement (corpus altéré → échec → restauration → vert), comme pour les specs 012 et 013.

### 4. Documentation

- `research/README.md` : entrée pour le script générateur ;
- audit : §3.4, §6.3 et Sprint 4 mis à jour ; fiche du constat (F-21) si le manque mérite une fiche ;
- `specs/014-end-to-end-replay/tasks.md` coché à la livraison.

## Risques

- **Fidélité du double de vision.** Le détecteur est doublé ; si `FramePipeline` change de contrat avec le détecteur, le test ne le verra pas. Mitigation : le test vérifie les **métadonnées produites par le pipeline réel** (qualité, régions, géométrie) et les champs consommés par la conversion — le contrat du détecteur lui-même reste couvert par les tests de vision existants.
- **Couplage au harnais de la boucle.** Les tests de boucle existants stubbent beaucoup ; le rejeu en utilise une partie (champs du contrôleur). Si ce harnais change, le test casse — acceptable : un changement de contrat de boucle doit casser un test end-to-end.
- **Durée.** Sans solveur natif, le rejeu doit tenir en quelques secondes ; mesuré et documenté (SC-005), et si un cycle devient lent, le corpus est réduit plutôt que le test désactivé.

## Quality Gates

- `pytest tests/test_end_to_end_replay.py` vert, falsification rejouée ;
- suite complète verte, `ruff` vert ;
- aucun fichier de `src/` modifié (vérifié par `git status` sur le diff).
