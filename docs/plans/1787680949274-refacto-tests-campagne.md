# Campagne Refacto + Tests — Poker-master

**Statut : Exécuté** (vérifié le 2026-12-01).
> Objectifs mesurés : `src/main.py` 836 l. (cible < 800, raté de 36), `src/vision/detector.py` 549 l., `src/api/server.py` 354 l. ; ruff complet en CI. Voir `docs/PLANS_REGISTRY.md`. Document daté : les chemins d'origine sont conservés.

---


## Objectif
Décomposer les 3 monolithes (`src/main.py` 3917 LOC, `src/vision/detector.py` 2626 LOC, `src/api/server.py` 1932 LOC), monter la couverture de 42% → 50%, et passer le lint ruff complet `[E,F,W,I,B,C4,UP]` en gate CI. **Break propre** : tous les imports sont mis à jour, les anciens chemins disparaissent (pas de facades de compat).

## État préexistant (à intégrer, pas refaire)
Une première campagne a déjà réduit `main.py` de 4694 → 3917 lignes avec des extractions **sous facades de compat** :
- `src/vision/button_classifier.py`, `src/vision/table_geometry.py`, `src/bot/preflop_support.py`, `src/runtime/policy_compare.py`
- `src/runtime/hardware.py` (profils VRAM), `src/data/redis_cache.py`, `src/utils/seed.py`
- Conséquence du break propre : dissoudre les ~21 références de façade dans `main.py` (`_get_button_classifier`, délégations `_policy_compare_*`, etc.) et mettre à jour les **5 fichiers de tests** qui importent `src.main` directement. Les tests utilisent aussi `object.__new__(SuperBotController)` — les garder fonctionnels après extraction.

## Contraintes
- Python 3.11, environnement `uv sync --extra dev`, exécution depuis racine repo (`package = false`).
- Ne pas casser le comportement runtime : refactor = déplacement pur de code, aucune logique modifiée.
- Chaque phase se termine par : `uv run pytest --cov=src --cov=poker --cov-fail-under=<palier>` vert + commit atomique.
- La CI actuelle (`python-tests.yml`) gate ruff sur `E9,F63,F7,F82` et couverture à 42%.

---

## Phase 1 — Split `src/main.py` (~3700 lignes de classe `SuperBotController`)

Décomposition par domaine, dans l'ordre des dépendances :

1. **`src/runtime/session.py`** : `_parse_bool_flag`, résolution session ID (`_get_runtime_session_id`, `_build_runtime_session_id`, `_utc_now`), `_resolve_runtime_flag`, sélection port runtime (`_select_available_runtime_port`, `_resolve_runtime_api_port`, `RUNTIME_PORT_CANDIDATES`).
2. **`src/bot/live_execution.py`** : bloc signatures/verrous/caches décision live — `_build_live_execution_*_signature`, `_build_live_decision_signature`, `_clear_live_*`, `_remember_locked_decision`, `_build_locked_decision_skip`, `_get/_remember_cached_live_decision`, `_should_suppress_duplicate_live_action`, `_should_suppress_recent_live_execution`, `_remember_live_execution`, `_evaluate_assisted_execution`. État porté par une petite dataclass `LiveExecutionState` injectée au controller.
3. **`src/bot/gate_flow.py`** : `_run_decision_gate_flow`, `_evaluate_fallback_execution_readiness`, `_handle_stale_live_frame`, `_on_action_gate_failure`, `_record_shadow_mode_failure`, `_record_runtime_failure`.
4. **`src/bot/metrics.py`** : `_build_local_metrics`, `_build_persisted_metrics_snapshot`, `_persist_runtime_metrics_snapshot` uniquement — les familles `_policy_compare_*` / `_runtime_ab_*` sont **déjà extraites** dans `src/runtime/policy_compare.py` (délégations restantes à dissoudre, tests dans `tests/test_policy_compare.py`).
5. **`src/bot/players_builder.py`** : `_build_players`, `_read_player_stack`, `_pair_stack_and_name`, `_pair_stack_quick`, `_known_stack_fallback`, `_infer_hero_seat_id`, `_ordered_stacks_by_table_geometry`, quarantine metadata.
6. **`src/bot/operator_snapshot.py`** : `_build_operator_snapshot`, `_build_observation_snapshot`, `_build_hitl_snapshot`, `update_operator_controls`, export dataset observation, bridge state (`_build/_publish_runtime_bridge_state`, `_apply_bridge_command`, `_process_bridge_commands`).
7. **`src/main.py` restant** : `SuperBotController` réduit à l'orchestration (init, wiring, boucle), `run_bot()`, checks admin → éventuellement `src/cli.py`. Cible < 800 lignes.

Méthode : déplacer les méthodes telles quelles vers des mixins ou classes collaboratrices (préférer collaborateurs explicites passés au constructeur quand l'état partagé est localisé ; mixins acceptés pour les méthodes purement utilitaires). Mettre à jour tous les imports dans `tests/` (nombreux tests référencent `src.main` directement) et scripts launchers si besoin.

## Phase 2 — Split `src/vision/detector.py`

1. **`src/vision/models.py`** : `DetectionResult`, `TableState` (+ pydantic models associés).
2. **`src/vision/template_store.py`** : `TemplatePreset` + chargement/cache templates extraits de `TemplateFallbackDetector`.
3. **`src/vision/template_detector.py`** : `TemplateFallbackDetector` (~1800 LOC) découpé si opportuniste en sous-fonctions pures testables (matching par région, scoring) sans sur-découper.
4. **`src/vision/detector.py` restant** : `PokerDetector` seul (orchestrateur détection + lecture cartes).

## Phase 3 — Split `src/api/server.py`

Découper `BotAPI` par groupe de routes (aiohttp) :
1. **`src/api/routes_runtime.py`** : `/status`, `/runtime-snapshot`, `/runtime-observation*`, `/operator-control`, `/runtime-timesfm-forecast`.
2. **`src/api/routes_history.py`** : `/runtime-history`, exports/imports historique.
3. **`src/api/routes_resolve.py`** : `/resolve`.
4. **`src/api/snapshots.py`** : `_build_runtime_snapshot_payload_async` et builders de payload partagés.
5. **`server.py`** : création app, routage, CORS, lifecycle `start()`/`stop()` (< 300 lignes).

## Phase 4 — Couverture 42% → 50%

Nouveaux tests ciblés sur ce que le split rend testable et sur les trous identifiés :
1. **`src/api/server.py`** : tests handlers via `aiohttp.test_utils` (snapshot payload, operator-control patch, resolve happy path + erreur solver, import/export historique).
2. **Modules extraits Phase 1** : `live_execution` (signatures/suppression doublons), `metrics` (summaries policy-compare/AB avec fixtures de décisions), `players_builder` (pairing stack/nom, fallback stack, hero seat).
3. **`win32_controller` / chemins clics sûrs** : tests unitaires des gardes (coordonnées invalides refusées, mode dry-run) sans interaction Windows réelle (mock Win32).
4. Relâcher le ratchet CI : `--cov-fail-under=45` puis `50` dès atteint localement (un palier par PR/commit pour garder la gate verte).

## Phase 5 — Ruff complet en gate

1. Inventaire : `uv run ruff check src tests --statistics` pour ventiler les ~2000 findings par règle.
2. Nettoyage mécanique d'abord : `ruff check --fix` (imports triés `I`, `UP`, `C4` autofix), commits séparés par famille de règles.
3. Corrections manuelles `B` (bugbear — souvent signaux réels) fichier par fichier ; vérifier chaque fix par les tests.
4. `W`/`E` restants : corrections triviales (whitespace, line-length déjà gérée par black à 100).
5. Basculer la CI sur le set complet : remplacer l'étape "Ruff (codes bloquants)" par `uv run ruff check src tests poker/tools`. Si quelques findings résiduels légitimes subsistent : `lint.per-file-ignores` ciblés documentés (pas d'ignore global).

## Ordre & validation globale

Séquence : Phase 1 → 2 → 3 (splits, un commit par monolithe) → 4 (tests + ratchet) → 5 (ruff). 

Validation après chaque phase :
- `uv run pytest --cov=src --cov=poker` vert, seuil courant respecté.
- `uv run ruff check src tests --select E9,F63,F7,F82` toujours vert pendant les splits.
- Smoke runtime : boot headless du controller splitté (`lancer.cmd` ou équivalent ; **NB** : `launch_pokermaster_v2_nobuild.cmd` cité initialement n'existe pas dans le repo).
- Fin de campagne : CI verte avec couverture ≥ 50% et ruff complet en gate.

## Risques
- **Régressions comportementales lors du déplacement des méthodes** : atténuation — déplacement pur, pas de renommage sémantique, tests existants comme filet.
- **Imports `src.main` dans `tests/`** : 5 fichiers seulement + usages `object.__new__(SuperBotController)` ; mise à jour mécanique mais vérifier que les tests d'override d'instance (`_read_action_button_text`, `_classify_action_button_label`) restent respectés après dissolution des façades.
- **Conflits avec worktrees `.claude/worktrees/`** : ne rien toucher dedans (gitignored).
- **Couverture diluée par les nouveaux modules** : les modules extraits entrent dans la mesure `--cov=src` ; les tests Phase 4 les visent explicitement.

## Hors périmètre (décidé plus tard)
- Hygiène repo (scripts patch/recover racine, legacy `poker/`), durcissement Go-Live, performance OCR/GPU — axes distincts non traités ici.
