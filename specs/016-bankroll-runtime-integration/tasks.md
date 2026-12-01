# Tasks: Branchement runtime du moteur de bankroll

**Input**: `specs/016-bankroll-runtime-integration/spec.md`
**Prerequisites**: spec `004` (moteur livré), spec `015` (constat du non-branchement)

## Phase 1: Constat et points d'insertion

- [x] T001 Vérifier le non-branchement : `grep -rn "session_manager\|SessionManager" src/ --include=*.py` → définition seule. Aucune limite de session appliquée.
- [x] T002 Identifier le point de fin de main fiable : `TableTracker._save_hand_history` (`src/bot/table_tracker.py`), appelé aux quatre frontières de main et **non** appelé par le reset de capture (`src/runtime/capture_context.py:122`).
- [x] T003 Identifier la source de la grosse blinde : `ActionController` (registre par site + `bot.site_profiles` + regex du titre), jamais persistée.

## Phase 2: Implémentation

- [x] T004 [US1] `src/main.py` : instancier `SessionManager` **avant** `TableTracker` (ordre d'initialisation), le passer au tracker principal, aux trackers de session multi-table, et au `RuntimeLoop`.
- [x] T005 [US1] `src/runtime/loop.py` : `RuntimeLoop.__init__(controller, session_manager=None)`.
- [x] T006 [US1] `src/runtime/loop.py` : `_sync_session_bankroll()` — initialise la session au premier stack héros observé (`initialize_session`), puis met à jour bankroll et BB (`update_bankroll_from_state`).
- [x] T007 [US1] `src/runtime/loop.py` : `_check_session_limits()` appelé après chaque itération de boucle ; déclenche `_trigger_session_shutdown()` (`is_running = False` + événement `lifecycle/session_stopped`).
- [x] T008 [US2] `src/bot/action_controller.py` : `resolve_big_blind()` (même source que le dimensionnement des mises) et mémorisation de `current_big_blind`.
- [x] T009 [US2] `src/bot/table_tracker.py` : `record_hand()` appelé dans `_save_hand_history()` quand le héros a deux cartes (pas de main fantôme sur changement de fenêtre).
- [x] T010 [US3] `src/bot/session_manager.py` : `update_bankroll_from_state()` et `check_safety_limits(hours_played, profit_loss_buyins, hands_today)` avec valeurs par défaut inchangées.

## Phase 3: Validation

- [x] T011 `ruff check` sur les six fichiers modifiés : vert.
- [x] T012 `pytest tests/test_bankroll.py tests/test_table_tracker.py tests/test_runtime_loop.py tests/test_runtime_loop_branches.py tests/test_frame_pipeline.py` : 74 passés.
- [x] T013 Non-régression des seuils historiques (4 h, −3 BI, +10 BI) : couverte par `tests/test_bankroll.py::test_default_limits_preserve_session_manager_behaviour`.
- [x] T014 Test dédié du déclenchement par la boucle : `tests/test_runtime_session_limits.py`, 5 tests (amorçage bankroll/BB, stop-loss, durée, silence sous seuils, absence de SessionManager). Le test a révélé un défaut réel : le contrôle était placé en fin d'itération, donc jamais atteint quand la boucle faisait `continue` (debounce, frame stale). **Corrigé** : le disjoncteur est évalué en tête de boucle.

## Critère de fin

- [x] `SessionManager` est instancié dans `main.py` et transmis au `RuntimeLoop` et aux trackers.
- [x] Après chaque itération, les limites sont évaluées sur des valeurs réelles (stack héros, BB résolue, mains comptées).
- [x] Une limite franchie arrête la boucle proprement.
- [x] `ruff` vert, tests des modules touchés verts.
- [x] Test de bout en bout du déclencheur (T014) : 5 tests, dont stop-loss et durée.
