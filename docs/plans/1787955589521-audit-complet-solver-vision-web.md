# Audit complet et exhaustif du système — solver, vision, site web, harmonie

**Statut : Partiel** (vérifié le 2026-12-01).
> Suivi interne daté 2026-09-03, antérieur aux specs `001`–`017` ; certains constats ouverts (boucle solve-jusqu'à-convergence, équité multiway exhaustive) ne sont pas repris. À recaler ou clore. Voir `docs/PLANS_REGISTRY.md`.

---


**Date** : 2026-08-28/29 · **Méthode** : revue directe du code (sans sous-agents), grep ciblés, vérification croisée des contrats Python ↔ Rust ↔ TS. Toutes les affirmations ci-dessous sont vérifiées sur le code, avec fichier:ligne.

---

# SUIVI D'IMPLÉMENTATION (mis à jour 2026-09-03)

Légende : ✅ implémenté en code (validé par lecture) · ⚠️ implémenté partiellement / reste du travail explicite · ❌ non fait.
Validation globale (2026-09-03, `.venv` Python 3.11.15) : ✅ **`pytest -q` : 1068 passed, 5 skipped** (skips pré-existants : Postgres indisponible, captures locales absentes, GPU absent) · ✅ **`cargo test --workspace` : 8 suites vertes** (55+4+4+1+2+24+19+13 passed, 0 failed) · ❌ smoke runtime + `npm run build/test` web toujours non exécutés.

- **Phase 0.5 — Zéro-approx solver (cœur)** : ⚠️ **partielle**. ✅ `epsilon_target`, `converged`, `ConvergenceNotReached`, `exploitability_exact` exposés (`src/v2_api.rs`) ; `HeuristicV1` refusé (`heuristic_range_refused`) ; chemin multiway échantillonné refusé en mode strict (`multiway_strict_refused`) ; warning `MultiwayApproximation` non retiré à l'entrée du chemin (`src/v2_api.rs:1019-1021`) ; paliers 8/16/32 supprimés (min 256, `solve_iterations_for_budget`) ; cap strict env-paramétrable `POKER_STRICT_MAX_ITERATIONS` (défaut 50 000) ; **bug fail-closed HU strict corrigé le 2026-09-03** (`response.fallback_reason = None` n'écrase plus `convergence_not_reached` — `src/v2_api.rs:1201-1206`). ⚠️ **Reste** : pas de boucle solve-jusqu'à-convergence par paliers ×2 avec mesure exacte après chaque palier ; équité multiway toujours Monte-Carlo 4000 échantillons (`src/multiway.rs:913-935`) — énumération exhaustive ≤ N_max (100k) non implémentée, les spots intractables sont refusés mais sans test dédié.
- **Phase 0.5.5 — Click-gate `no_blueprint`** : ✅ veto explicite inséré (`src/bot/live_execution.py:369-383`) **avant** la branche générique `fallback_passive_ready` : `fallback_used` + `fallback_reason ∈ {no_blueprint, bet_out_of_quantization_tolerance}` ⇒ `solver_fallback_no_blueprint`, `auto_execute=False`, `requires_operator_action=True`, pas de clic. Couvre le nouveau motif `no_blueprint` (MISS blueprint OU refus de quantification, le provider mappe les deux sur `no_blueprint` avec détail `native_reason`) — donc le check `live_execution.py:359-362` demandé au plan est satisfait en code. ✅ test dédié ajouté le 2026-09-03 (`tests/test_main_decision_gate_replay.py:1815`, CHECK passif + `fallback_reason="no_blueprint"` ⇒ `solver_fallback_no_blueprint`, `auto_execute=False`, `manual_required`) — **passé dans la suite du 2026-09-03**.
- **Phase 0.5.6 / 4.1 — Clé de cache + ε + confiance** : ✅ helper partagé `src/solver/spot_key.py::spot_cache_key` (pot/stack/rake 4 décimales, `conf` 2 décimales quand fournie, `eps` 6 décimales + `bpv` quand fourni, sha256 JSON trié) ; `blueprint_key` (`src/solver/blueprint_store.py:50-84`) délégué sans conf/ε par construction ; `_blueprint_key` provider + audit + générateur utilisent exactement ce helper ⇒ parité générateur↔live par construction, couverte par `tests/test_blueprint_live_lookup.py:111-128`. Note : la parité Python↔Python remplace l'exigence historique « octet-compatible avec la clé disque Rust » — le cache disque Rust (`file.rs`) n'est plus le store du blueprint (JSONL `config/blueprint/blueprints.jsonl`), le test de parité bloquant 6g est donc satisfait côté Python, pas côté Rust.
- **Phase 0.6 — Blueprint offline** : ⚠️ **squelette + infrastructure, couverture réelle ≈ vide**. ✅ matrice `config/blueprint_matrix.json` (ε=0.001, menu/tol PROVISOIRES, 2 spots HU river) ; `scripts/blueprint_gen.py` (generate strict converged-only + audit `--strict` exit 2 si < 1.0) ; `BlueprintStore` converged-only (refuse l'écriture/lecture non-convergé, `record_miss` dédup, `audit` par format) ; lookup-only live `POKER_LIVE_LOOKUP_ONLY=1` (`src/solver/provider.py:345-348`) avec MISS ⇒ `no_blueprint`, actions vides ; `go_live_gate` bloque si couverture format courant < 1.0. ❌ **Reste** : aucun `config/blueprint/blueprints.jsonl` généré (répertoire absent/vide) ; spins préflop complet + 6-max tractable non énumérés (spots `[]`) ; aucune campagne de génération exécutée.
- **Phase 0.6.5/0.7 — Quantification des mises** : ⚠️ **constantes + refus + télémétrie OK, calibration non exécutée**. ✅ `src/solver/bet_quantization.py` (menu 7 nœuds, tol ±2% pot, `POKER_BET_MENU`/`POKER_BET_TOLERANCE`, all-in bypass) ; `_check_bet_quantization` ⇒ refus `bet_out_of_quantization_tolerance` mappé `no_blueprint` + `record_miss` ; logger `src/runtime/bet_logger.py` (JSONL + dédup, hook `decision_maker`) ; `research/bet_tolerance_study.py` + rapport `docs/bet_tolerance_report.md` (verdict PROVISOIRE si vide, protocole ΔEV non exécutable sans contexte spot complet) ; `go_live_gate` bloque sans rapport frais ≤ 30 j. ❌ **Reste** : `evidence/bet_observations.jsonl` vide/absent ⇒ rapport jamais généré avec données réelles ; protocole ΔEV (taille exacte vs nœud) non exécuté ; re-sourçage littérature (AAAI 2011, AAMAS 2011, Libratus 2017) non refait.
- **Phase 1 — Parallélisme vision↔lookup** : ✅ `DecisionScheduler` (`src/runtime/decision_pipeline.py`, queue maxsize=1 avec remplacement, gardes spot_key + âge 2.0 s, fallback série `POKER_SERIAL_DECISION=1`, métriques published/processed/stale/replaced/in_flight/frames_during/end_to_end/decision_ms) câblé dans `src/runtime/loop.py` (publish snapshot stabilisé, `_on_parallel_decision_result`, debounce 0.03/0.12/0.02 préservé). Tests `tests/test_parallel_decision_pipeline.py` écrits. ❌ suite non exécutée ; parité live lookup-only (jamais de `solve_spot_v2` online) vérifiée par lecture du provider mais pas par test d'intégration.
- **Phase 1.5 — Environnement** : ✅ garde `ensure_python_version()` bloque tout sauf 3.11 (exit 3) dans `src/main.py` ; `.venv` 3.11. Réparation `pip` via `ensurepip` : ❌ non vérifiée.
- **Phase 2 — gto_server** : ✅ `spawn_blocking` solve CPU, sémaphore cores−1, attente permit 5 s ⇒ 503, timeout par requête (défaut 300 s, `POKER_SOLVE_TIMEOUT_SECS`), logs par requête réduits à `debug!`. ❌ test de charge (20 solves, p95 /health < 50 ms) non exécuté.
- **Phase 3 — Web legacy** : ✅ `API_URL` ⇒ `http://127.0.0.1:8005`, `.env.development` 8000⇒8005, `useDlLink` sans fetch (`DL_LINK_ENDPOINT=null`, état indisponible, pas de spinner), `OfflineBanner` dismissible sur les 6 vues legacy, `deps` + `react-ga` retirés, README ports corrigés. ❌ `npm run build` + `npm test` + capture Tauri + vérification onglet réseau non exécutés.
- **Validation 6a-i (zéro-approx)** : ✅ tests écrits **et passés le 2026-09-03** (subset : 74 passed) : MISS⇒`no_blueprint` sans clic, HIT convergé `backend=blueprint`, parité clés, refus non-convergé persistant, refus quantification, couverture gate < 1.0 bloque / 1.0 + rapport frais passe, pipeline parallèle. Correctifs du jour : assertion 68% hors tolérance corrigée en 70% (le menu contient 0.66, Δ 2% à 68% ⇒ quantifié, pas refusé) ; tests gate blueprint dotés de `readiness` actionable + `validation` fully_valid (exigés par le gate indépendamment du blueprint). Côtés Rust strict déjà couverts par `tests/v2_api.rs` : `strict_mode_refuses_heuristic_ranges`, `strict_mode_refuses_sampled_multiway`, `strict_mode_heads_up_reports_convergence` — **passés** (`cargo test --workspace` vert). ❌ manquent toujours : 6a (spot jouet push/fold Kuhn-like `exploitability_exact < ε` via BR exhaustif indépendant), 6b (génération avec `max_wallclock_s` inatteignable ⇒ non écrit), 6e (équité exhaustive ≤ 100k = analytique), parité clé Python↔Rust historique devenue sans objet (cf. 0.5.6).
- **Prochaine étape recommandée** : (1) ✅ fait : test veto `no_blueprint` ajouté + `pytest -q` + `cargo test --workspace` verts ; (2) lancer une génération HU réelle (`blueprint_gen.py generate`) pour matérialiser la couverture ; (3) collecter `evidence/bet_observations.jsonl` puis générer le rapport de tolérance avant tout go-live ; (4) smoke runtime + `npm run build/test` web.

---

## Périmètre audité

| Sous-système | Localisation | Rôle vérifié |
|---|---|---|
| Solver core | `src/*.rs` (crate `postflop_solver`) | CFR postflop, V1 `solve_spot` (`gto_api.rs:249`), V2 `solve_spot_v2` (`v2_api.rs:913`) |
| Serveur solver | `gto_server/src/main.rs` | axum sur `127.0.0.1:8765` : `/health`, `/solve`, `/equity`, `/range-strength`, `/v2/solve`, `/v2/llm/assist` |
| Bridge natif | `python_bindings/` | pyo3 via `SolverProvider` (natif → HTTP → fallback) |
| Décision Python | `src/solver/provider.py`, `src/bot/decision_maker.py` | solve hors event-loop + cache LRU + timeouts |
| Vision | `src/vision/` (28 modules), `src/runtime/hardware.py` | capture multi-backend, YOLO, RapidOCR parallèle |
| Boucle runtime | `src/runtime/loop.py`, `frame_pipeline.py` | pipeline frame → OCR → gate → solve → clic |
| Site web | `website/` | React 18 + Vite + Tauri, deux couches d'API (moderne locale, legacy externe) |
| API runtime | `src/api/server.py` | aiohttp sur `8005`, CORS correct |

---

## Verdict global

**Le système est sain architecturalement, mais il n'est pas "parfait" et deux objectifs exprès de la demande ne sont pas atteints :**

1. « Le jeu disponible sur le site web » — **partiellement câblé** : la couche moderne est correcte, les vues legacy pointent sur une API externe morte localement.
2. « Vision et solver en parallèle, en même temps » — **partiellement vrai** : la capture est parallèle, la production de décisions ne l'est pas.
3. « Solver parfait / aucune approximation » — **non** : 7 sources d'approximation identifiées (itérations plafonnées par budget, seuil 0.5 bb/100, MCCFR échantillonné, equity Monte Carlo 4000 draws, warning d'approximation retiré prématurément, range heuristique V1, fallback FOLD joué). Voir section « Exigence transversale » ci-dessous.

---

## Findings (corrigés au fil de l'audit croisé)

### CRITIQUE

**C1 — Vues legacy du site web branchées sur une API externe inexistante localement**
- `website/src/views/config.tsx:5` : `API_URL = VITE_REACT_APP_API_URL || "https://dickreuter.com:7778"`.
- Consommateurs de cet `API_URL` externe : `TableMapper.tsx:7`, `StrategyAnalyzer.tsx:13`, `TableAnalyzer.tsx:6`, `PreFlopStrategy.tsx:3`, et `useDlLink()` utilisé par `Purchase.tsx:7` et `routes/NavBar.tsx:4` (→ `POST /get_internal`).
- Aucun de ces endpoints legacy (`/get_internal`, `/get_stacked_bar_data_react`, `/get_scatterplot_data`, `/save_button_selection`, `/save_preflop_values`…) n'existe dans le code local (`src/api/`, `gto_server/`, grep : 0 résultat).
- `website/.env.development` cible `http://localhost:8000` : **port sans serveur** (l'API runtime Python est sur 8005, le solver sur 8765). Même en dev, ces vues sont cassées.
- **Correction de mon audit initial** : la couche moderne EST bien câblée en local — `website/src/lib/runtime.ts:4-5` (8005/8006 + 8765), `solverStudio.ts:2-4` (8765 avec fallback 8005), `botCockpit.ts`, `configLab.ts:495-505`, `replayAnalytics.ts:476-486`. CORS ok des deux côtés : `gto_server/main.rs:296-311` (5173, 1420, tauri.localhost…), `src/api/server.py:100-133` (aiohttp_cors, mêmes origines).
- Sévérité réelle : l'app Tauri/Vite **fonctionne** pour les écrans modernes ; les 6 vues legacy affichent des erreurs ou des données externes.

**C2 — Décisions non concurrentes : la boucle attend chaque solve**
- Le solve est exécuté hors event-loop : `decision_maker.py:1581-1584` `asyncio.to_thread(self._call_solver_backend, ...)` avec `asyncio.wait_for` (timeout 1.2 s, `provider.py:27`) — l'event loop n'est PAS bloqué, et la capture dxcam/WGC continue sur ses threads natifs (`capture.py`).
- **Mais** le pipeline est sérialisé par frame : `loop.py:310` `flow_result = await self._run_decision_gate_flow(...)` — le traitement de la frame suivante (OCR → gate) n'est démarré qu'après la fin du solve + décision + clic.
- Conséquence mesurable : cadence de décision = 1/(capture+OCR+debounce 0.12 s+solve ≤1.2 s+clic). Pendant un solve long, aucune décision ne se prépare en arrière-plan.
- Il y a bien debounce actif (`loop.py:267-284` : `_live_debounce_reset_sleep_s` 0.03 s, fenêtre stable 0.12 s, poll 0.02 s, cf. `config.json:27-29`).
- Ce qui est réellement parallèle aujourd'hui : capture (threads natifs), OCR multi-moteurs (`ocr.py:736-740` ThreadPoolExecutor), dataset writer (`loop.py:241-245` `create_task`). Ce qui ne l'est pas : solve ↔ traitement de la frame suivante.

### HAUTE

**H1 — gto_server : solve CPU-bound sur les workers async Tokio**
- `gto_server/src/main.rs:44` : `solve_spot(req)` appelé inline dans `solve_handler` ; grep `spawn_blocking` dans `gto_server/` = **0 résultat**. Un solve lourd occupe un worker Tokio ; sous multi-table, `/health` et les autres requêtes peuvent attendre.
- Le chemin privilégié étant natif pyo3 (`provider.py`, native-first), l'impact est limité au fallback HTTP et aux appels du site SolverStudio — à corriger quand même.

**H2 — Environnement Python hors spec**
- Python système : 3.12.10 ; README exige 3.11. `.venv` = 3.11.15 (bien), mais **`pip.exe` absent** de `.venv\Scripts\` → installations/réparations impossibles sans `ensurepip`.
- Aucun garde-fou de version au démarrage (`src/main.py` vérifie l'admin via `ShellExecuteW runas`, pas la version Python).

**H3 — Solve cache : confiance d'état non incluse dans la clé** _(supersédé par Phase 0.5.6 — clé avec ε + confiance, jamais de cache `converged=false`)_
- `decision_maker.py:443-445` : LRU 256 entrées, TTL 10 s. Clé (`_solve_cache_key`, ligne 544) = main/plage/board/pot/stack/actions/spot/position/rake/historique — **`state_confidence` absent**.
- Mitigation partielle vérifiée : `decision_maker.py:590` rejette/filtre les réponses `fallback_used` avant usage, et le gate live refuse les clics fallback (`live_execution.py:359-362`). Risque résiduel : une réponse V2 contenant des warnings OCR (basée sur confiance faible) servie pour un état frais à haute confiance.

### MOYENNE / BASSE

- **M1** Élévation admin obligatoire (`src/main.py:28-36`) sans mode dégradé documenté.
- **M2** Logs `info!` par requête dans `gto_server` (board/pot en clair dans les logs) — bruit + fuite légère de données de jeu dans les fichiers de log.
- **M3** `website/package.json` : dépendance fantôme `"deps": "^1.0.0"`, `react-ga` (GA3 mort) coexistant avec `react-ga4`.
- **M4** `config.json:79` : DSN `__CHANGE_ME__` ; la DB est optionnelle et son échec est contenu (`loop.py:49-51` try/except puis continue) — OK, mais l'erreur est loggée ERROR au boot même en usage sans DB.
- **B1** `poker/` (V1 archivée) toujours importable ; risque de collision de symboles (deux modèles `TableState` historiques).

## Points forts (vérifiés dans le code)

- Contrat V2 robuste : `v2_api.rs:913-927` émet des warnings typés (`MultiwayApproximation`, `OcrLowConfidence` seuils 0.65/0.7, `UnsupportedSpot`) ; multiway = approximation explicite, jamais silencieuse.
- Chaîne de sécurité fallback complète : provider → `fallback_used`/`fallback_reason` (`decision_maker.py:1599-1641`) → gate (`gate_flow.py:358-420`) → blocage clic (`live_execution.py:359-362`).
- Capture : 4 backends (dxcam, windows-capture WGC, win32 BitBlt, PIL) avec métadonnées de fraîcheur (`FrameMeta`, `capture.py:46-52`), rejet des frames trop vieilles (`_max_live_frame_age_s`, `loop.py:292-297`).
- Hardware profilé : `hardware.py:149` détection GPU, profils A→D, `PYTORCH_CUDA_ALLOC_CONF` posée avant import torch (`main.py:43-54`).
- Aucun secret en clair : `config.json` utilise `${VAR:-}` ; `.env` n'est pas committé.
- Health monitor câblé dans le provider (`provider.py:49`).

---

# Automatisation 100% : limites documentées et pistes second temps

Ce que le bot **ne pourra pas faire en 100% automatique** sous la contrainte « zéro approximation », et ce qui peut être envisagé plus tard.

| # | Limite | Cause | Comportement prévu (Phase 0.6) | Résolution possible en 2ᵉ temps |
|---|---|---|---|---|
| L1 | **Postflop multiway (≥ 3 joueurs)** | Explosion combinatoire des arbres multiway ; convergence exacte non calculable dans le temps disponible, même offline | Refus d'agir (`no_blueprint`) | (a) Longues campagnes MCCFR offline avec mesure BR exacte sur arbre échantillonné + indicateur de qualité borné ; (b) réduction d'arbre contrôlée avec **erreur mesurée et bornée explicitement** (si un jour une tolérance chiffrée est acceptée) ; (c) sous-solver en ligne sur sous-jeux isolés (technique « depth-limited solving » à la DeepStack/Libratus, avec génération de continuations exactes à la frontière) |
| L2 | **Préflop complet 6-max** (3-bet/4-bet multiway, squeezes) | Même cause, taille des arbres × nombres d'adversaires | Refus hors spots tractables (push/fold, open/iso) | Charts pré-calculées figées issues de solveurs externes reconnus (GTO Wizard/piocloud exports) intégrées comme **constantes offline validées** — reste « exact » côté bot car la donnée n'est pas approximée à l'exécution ; ou couverture itérative guidée par les misses réels (Phase 0.6.8) |
| L3 | **Mises adverses hors tolérance de quantification** | Menu de mises discret (`BetSizeSpec`) vs mises réelles continues | Refus si |Δ| > tolérance (reco 2% pot) | (a) Densification du menu offline guidée par les distributions de mises réellement observées ; (b) **interpolation entre nœuds voisins uniquement si** l'erreur introduite est mesurable et bornée (sinon hors scope « zéro approx ») ; (c) arbres avec custom sizes ajoutés à la demande (mises fréquentes détectées par télémétrie) |
| L4 | **Décisions ICM (tournois / spins avec payout)** | Le solveur est chip-EV (cEV) ; l'ICM transforme les utilités, et l'équilibre multiway sous ICM n'a pas de solution exacte calculable standard | Spots ICM non marqués = traités cEV (biais connu, documenté) ; ou refus si configuré `icm_required=true` | (a) Passage des utilités cEV → $EV (transformation ICM bien définie en heads-up/spin final) dans l'évaluation des feuilles ; (b) bornage explicite de l'erreur ICM résiduelle multiway et refus si non bornable |
| L5 | **Adversaires qui dévient fortement / reads humains** | Un blueprint GTO est fixe ; exploiter un adversaire exige un modèle d'opponent (approximation par nature) | Aucun ajustement explo ; stratégie équilibre pure | Module d'exploitation optionnel, **clairement séparé** du mode « zéro approx », avec ses propres garanties (jamais actif simultanément sans drapeau explicite) |
| L6 | **UI des rooms : changements de layout, CAPTCHA, demandes de confirmation** | La vision reconnaît les tables connues ; un redesign de la room casse le mapping ; les CAPTCHA sont conçus pour bloquer l'automation | Refus (decision gate refuse l'état incohérent ; HITL existant) | (a) Re-mapping assisté via le table mapper du site (Phase 3) ; (b) pipeline de re-labeling + retraining YOLO (`scripts/`) sur nouvelles captures ; (c) pour CAPTCHA : volontairement **hors scope** — intervention humaine |
| L7 | **Déconnexions / latency spikes / timebank** | Hors contrôle du bot | `decision_stale` / sit-out auto | Reconnexion auto + relecture de l'historique de main (tracker) pour reprendre l'état ; timebank management policy (réserver/auto) à définir seulement si souhaité |
| L8 | **Vues legacy du site web** | Endpoints legacy absents du backend V2 | Bannière « non disponible » (Phase 3) | Exposition d'agrégats dans `src/api/` (runtime-history déjà partiel) puis recâblage des vues |
| L9 | **Windows uniquement** (capture dxcam/WGC, clics) | Backends de capture Windows-only | N/A (contrainte d'environnement) | Backend de capture Linux (X11/wlroots) + remapping clic — portage matériel, pas théorique |

Principes transverses pour tout ajout « second temps » :
1. Toute nouvelle capacité est soit **exacte** (blueprint/mesure bornée démontrée), soit livrée dans un **mode séparé explicitement non-GTO** — jamais mélangée silencieusement au mode zéro-approximation.
2. La télémétrie des refus (`no_blueprint`, `decision_stale`, misses de quantification) est le backlog priorisé de la phase 2 : on traite d'abord les refus les plus fréquents réellement observés en live.

---

# Plan de remédiation (ordre d'exécution)

## Exigence transversale : « zéro approximation » (décidée 2026-08-29)

**Décision retenue** : ε ≈ 0 mesuré + **refus d'agir si non atteint**. Le Nash exact NLHE n'étant pas calculable en temps fini, la définition opérationnelle est : *le solve continue jusqu'à convergence mesurée exactement (best-response complet sur l'arbre) < ε = 0.1% du pot ; sinon aucune action n'est prise (aucune heuristique, aucun clic, aucun fallback joué).*

Inventaire des approximations à éliminer (toutes vérifiées dans le code) :

1. **Palier d'itérations piloté par le budget temps** — `v2_api.rs:1237-1246` : `solve_iterations_for_budget` fige 8→2000 itérations selon `time_budget_ms`. Une réponse « convergée » est retournée alors qu'elle est juste « temps écoulé ».
2. **Seuil d'acceptation permissif** — `v2_api.rs:1226` : `target_exploitability: 0.5` hardcodé (bb/100), non exposé, jamais vérifié côté Python avant clic.
3. **MCCFR à échantillonnage externe (multiway)** — `multiway.rs:1`, `sample_deal` (l.482), `sample_next_card` (l.597) : les deals/rivers sont échantillonnés, pas énumérés → la variance d'échantillonnage est une approximation non mesurée.
4. **Equity Monte Carlo (multiway)** — `multiway.rs:913-934` : equity évaluée sur 4000 échantillons ; la « convergence » affichée vient d'un estimateur bruité.
5. **Masquage du warning d'approximation** — `v2_api.rs:957` : dès que le chemin multiway est pris, `warnings.retain(... != MultiwayApproximation)` retire l'étiquette alors que le solveur échantillonne. Le warning dépend du **chemin de solve**, pas de la **convergence mesurée**.
6. **Modèle de range heuristique** — `v2_api.rs:119,768` : `HeuristicV1` peut produire une décision sur range estimée.
7. **Fallback joueur** — `decision_maker.py:1884` : `_fallback_action` joue FOLD sans solve ; gardé comme *refus d'agir* (aucun clic), jamais comme décision substitutive.

## Phase 0.5 — Zéro-approximation solver (cœur de la demande, prioritaire)

1. **Mesure exacte, critère de convergence** : pour chaque solve (heads-up `solver/` et multiway `multiway/`), calculer l'exploitabilité par **best-response exhaustif** (énumération complète, pas d'échantillonnage) ; 4000-sample MC (`multiway.rs:913`) remplacé par énumération des deals quand combinatoire ≤ N_max (paramétrable, ex. 100k), sinon spot **refusé** (pas de réponse).
2. **Boucle solve-jusqu'à-convergence** : remplacer `solve_iterations_for_budget` par itération par paliers (ex. ×2, min 256) avec mesure exacte après chaque palier, arrêt quand `exploitability < ε` ; garde-fou `max_wallclock_s` (par spot, génération offline, ex. 600 s) → si dépassé : le spot n'est **pas écrit** au blueprint (`convergence_not_reached` en métadonnée de génération) — jamais de réponse à moitié convergée traitée comme valide, en live comme offline.
3. **Supprimer les paliers 8/16/32** (tests à adapter : ceux-ci existaient pour la CI rapide — les tests unitaires gardent un spot minuscule qui converge réellement, ou acceptent `convergence_not_reached`).
4. **Réponse / entrée blueprint typée** : `SolveResponseV2` expose `converged: bool` + `exploitability_exact: f32` + `epsilon_target` ; `MultiwayApproximation` re-émis tant que `!converged` (ne plus retirer le warning à l'entrée du chemin multiway — `v2_api.rs:957`) ; en live la réponse vient toujours du blueprint donc `converged=true` par construction, vérifié au chargement.
5. **Fail-closed partout** :
   - `RangeModel::HeuristicV1` → refus de solve (pas de décision sur range heuristique) ;
   - En live : le seul chemin est le **lookup blueprint** (Phase 0.6). Si MISS ou `converged=false` en base → aucune action (`fallback_reason="no_blueprint"` ; le click-gate refuse — vérifier que `live_execution.py:359-362` couvre ce nouveau motif).
6. **Cache** : clé inclut `ε` et version du blueprint ; jamais de réponse `converged=false` en base persistente (superséde H3).
7. **Préflop multiway** (`v2_api.rs:968`, pot injecté 1.5bb) : résolu à ε offline dans le blueprint (Phase 0.6). Si l'énumération BR est intractable même offline → ces spots/configs sont simplement **exclus de la matrice blueprint**, pas approximés.
8. **Kill-switch kill-switch** (`v2_api.rs:942-955`, `multiway_max_players_limit()`) : le seuil + comportement « fallback » documentés et loggés en WARN structuré.

## Phase 0.6 — Blueprint pré-calcul offline complet (décidé 2026-08-29)

**Ordre de construction par dépendance** : d'abord HU (le blueprint est aussi réutilisé par le postflop 6-max), puis spins 3-way, puis 6-max préflop. Ne jamais commencer un étage tant que l'étage précédent n'est pas à couverture 1.0.

**Décision** : si le live n'a pas le temps de converger à ε, on ne compromet JAMAIS la qualité — on déplace tout le solve en amont. Le live devient **look-up seulement** ; une absence de blueprint = refus d'agir (jamais d'approximation).

**Tous les formats (décidé 2026-08-29) — couverture par étages, contradiction gérée honnêtement** : « tous les formats pré-calculés exhaustifs » est mathématiquement impossible à 6-max ; on supporte donc tous les formats, mais chaque format a une **couverture réaliste** et le bot refuse tout spot hors couverture.

1. **Coverage explicite** : `config/blueprint_matrix.json` liste par format les configurations couvertes (structure blinds, stacks, actions ouvertes, ranges par position). Tout hors matrice n'existe pas pour le bot.

2. **Étages de couverture par format** :

   | Format | Préflop | Postflop |
   |---|---|---|
   | **Heads-up cash** | complet exact | complet exact (spots tractables) |
   | **Spins / 3-way** | complet exact (stacks courts) | arbres restreints par fréquence, sinon refus |
   | **6-max cash** | spots tractables (push/fold, open/iso vs menus discrets) | **sous-arbres heads-up uniquement** (pot devenu HU après folds → réutilise le blueprint HU) ; postflop multiway = refus |

   Le postflop 6-max multiway reste hors portée du « zéro approximation » — c'est un fait théorique, pas une limite du code. Le bot s'abstient sur ces spots.

3. **Producteur offline** : `blueprint_gen` (Rust bin ou script Python qui drive le solver) énumère les spots de la matrice, les résout à ε (Phase 0.5.2), écrit dans le cache disque (`file.rs`) avec clé déterministe identique à celle du runtime. Spots non convergés : exclus de l'écriture, listés dans un rapport de misses.

4. **Clé de lookup live** : `_solve_cache_key` (Python) doit être octet-compatible avec la clé du cache disque Rust (même normalisation ranges/pot/stack/historique) — test de parité Python↔Rust bloquant.

5. **Quantification des mises adverses — approche fondée sur les mesures (décidé 2026-08-29, pas de chiffre arbitraire)** :
   - **État des données** : aucune distribution de mises réelles exploitable dans le repo (`dataset/poker_lab_store.sqlite` n'est lu par aucun module ; `opponent_datasets.py` a des fréquences d'actions, pas des tailles). Interdit donc de fixer la tolérance « au doigt mouillé ».
   - **Littérature (à re-vérifier par l'agent avec accès web complet)** : Hawkin/Holte/Szafron AAAI 2011 (coût d'abstraction = distance EV, pas delta de taille) ; Ganzfried & Sandholm AAMAS 2011 (rendements décroissants rapides de la densité du menu) ; Brown & Sandholm Libratus Science 2017 (~14 tailles suffisent, niveau superhumain) ; pratique solveurs : menus {25,33,50,66,75,100,150}% pot, résidu de quantification < 2–3% pot sous le bruit de convergence.
   - **Protocole à implémenter (Phase 0.7)** : (a) logger en live les mises adverses brutes observées → histogramme par street ; (b) choisir le menu et la tolérance qui minimisent la masse de refus sous contrainte d'abstraction-coût mesuré par le solveur : pour les tailles observées les plus fréquentes, résoudre avec la taille exacte ET avec le nœud du menu, et n'accepter la quantification que si ΔEV ≤ ε_abstraction (reco initiale : ε_abstraction = ε/10 = 0.01% pot, à justifier par mesure) ; (c) toute mise hors tolérance calibrée → `no_blueprint` (jamais d'arrondi silencieux).
   - **Valeur par défaut provisoire** (tant que la télémétrie n'a pas tourné) : menu {25, 33, 50, 66, 75, 100, 150}% pot, tolérance ±2% pot, marquée « à recalibrer » dans le code.

6. **Live** : `DecisionMaker` ne résout plus en ligne ; lookup mémoire/disque pré-chauffé au boot ; MISS → `fallback_reason="no_blueprint"`, aucune action.

7. **Complétude** : commande `blueprint audit` (couverture réelle vs matrice, % par format) ; bloquant pour le go-live : `go_live_gate.py` exige la couverture attendue du format courant à 1.0.

8. **Télémétrie de misses** : tout spot live hors blueprint est loggé (`evidence/`) pour alimenter la prochaine génération offline.

9. **Densité du menu de mises** : calibrée pour que la majorité des mises adverses tombent dans la tolérance du point 5 ; compromis honnête entre taille du blueprint et taux de MISS. Paramétrable dans la matrice.

## Phase 0.7 — Calibration empirique de la quantification (décidée 2026-08-29)

1. Ajouter un logger de mises adverses brutes (montant, street, pot à l'instant) dans `src/runtime/` (fichier JSONL append-only).
2. Script `research/bet_tolerance_study.py` : agrège l'histogramme des mises observées ; pour chaque taille représentative, résout le spot avec taille exacte vs nœud menu, mesure ΔEV ; produit `docs/bet_tolerance_report.md` avec le menu et la tolérance retenus.
3. Verrou `go_live_gate` : bloque si la tolérance configurée n'a pas de rapport de validation à jour.
4. Recherche documentaire à refaire avec un accès web fonctionnel : Hawkin & al. AAAI 2011, Ganzfried & Sandholm AAMAS 2011, Brown & Sandholm Science 2017 (Libratus), docs PioSOLVER — les conclusions citées dans Phase 0.6.5 doivent être re-sourcées avant d'être considérées comme validées.

## Phase 1 — Vrai parallélisme vision ↔ solver (C2)

**Reformulation post-décision blueprint** : le solver ne tourne plus en live du tout. Le parallélisme à construire est : vision (capture+OCR) // lookup blueprint // boucle de décision. Plus simple, plus déterministe.

1. Dans `src/runtime/loop.py` : le pipeline frame publie le snapshot canonique dans une `asyncio.Queue` (maxsize=1, remplacement).
2. Worker décision : consomme le snapshot, fait le **lookup blueprint** (sync, <5 ms : lecture mémoire/disque pré-chauffée au démarrage), stocke décision + `spot_key` + `blueprint_hit`.
3. Exécuteur de clic : ne clique que si `spot_key` == spot courant ET `blueprint_hit=True` ET âge < seuil (reco 2 s) ; sinon no-op (`no_blueprint` / `decision_stale`).
4. **Pas de solve live** : supprimer le chemin `solve_spot_v2` online de `provider.py` en mode live, ou le forcer à `lookup_only=True` (param config explicite `POKER_LIVE_LOOKUP_ONLY=1`). Garder le solve en ligne UNIQUEMENT pour les scripts offline (`research/`, blueprint gen).
5. Préserver le debounce OCR existant (`loop.py:267-284`, config.json:27-29) côté producteur.
6. Métriques : `frame_ms`, `ocr_ms`, `lookup_ms`, `blueprint_hit_rate`, `end_to_end_ms` dans `HealthMonitor`.

## Phase 1.5 — Environnement (bloquant)
1. `python3.11 -m venv` / réparer pip : `.venv\Scripts\python -m ensurepip --upgrade` puis `pip install -r requirements/`.
2. Garde de version au boot de `src/main.py` : refuser `sys.version_info[:2] != (3, 11)` avec message actionnable.

## Phase 2 — gto_server (H1)
1. Envelopper `solve_spot`, `solve_spot_v2`, `evaluate_equity` dans `tokio::task::spawn_blocking`.
2. Sémaphore de concurrence (cores−1) + timeout handler.
3. Réduire le log par requête à `debug!`.

## Phase 3 — Site web : fermer les vues legacy (C1)
Décision retenue (recommandation) : **ne pas recréer les endpoints legacy** ; rebrancher ou désactiver proprement.
1. `config.tsx` : supprimer le fallback `dickreuter.com:7778` ; `API_URL` pointe sur `http://127.0.0.1:8005` (cohérent avec `.env.development` à corriger 8000→8005).
2. `NavBar/Purchase` (`useDlLink`) : lien statique local ou endpoint `/download` à créer ; au minimum, gérer l'échec proprement (pas de spinner infini).
3. `StrategyAnalyzer`, `TableAnalyzer`, `PreFlopStrategy`, `TableMapper` : soit recâblage sur des endpoints runtime existants (`/runtime-snapshot`, `/runtime-history`), soit bannière « non disponible en mode local » masquable.
4. Vérifier l'origine du build de prod (`tauri.localhost` déjà en CORS des deux backends, bon).

## Phase 4 — Durcissement cache et hygiene
1. `decision_maker.py` : ajouter `state_confidence` (quantifiée, ex. 2 décimales) à `_solve_cache_key`, ou ne cacher que les réponses sans warnings OCR.
2. `website/package.json` : retirer `deps`, `react-ga`.
3. Doc README : corriger les ports (8005 runtime, 8765 solver) et supprimer la mention dickreuter des exemples V2.

---

## Validation (agent d'implémentation)

1. `.venv\Scripts\python -m pytest -q` — vert.
2. `cargo test --workspace` — vert (`v2_api` multiway, cache disque).
3. `.\smoke_test_windows.ps1` — passe avec le garde Python 3.11.
4. Nouveau test `tests/test_parallel_decision_pipeline.py` : solve mocké à 800 ms ⇒ ≥3 frames ingérées pendant le solve ; jamais de clic sur `spot_key` périmé ; TTL cache respecté.
5. Test charge gto_server : 20 solves concurrents, p95 /health < 50 ms pendant la rafale.
6. **Tests zéro-approximation (mode blueprint)** : (a) solve d'un spot jouet connu (push/fold Kuhn-like) vérifie `exploitability_exact < ε` via BR exhaustif indépendant ; (b) spot multiway avec `max_wallclock_s` inattingible en génération → **pas écrit au blueprint** ; (c) en live `POKER_LIVE_LOOKUP_ONLY=1` : spot hors blueprint → aucun clic (`live_execution` refuse, `fallback_reason="no_blueprint"`) ; (d) aucune entrée du cache persistant n'a `converged=false` ; (e) equity multiway : énumération exhaustive (≤100k deals) égale l'analytique sur spots jouets ; (f) `HeuristicV1` demandée → refus ; (g) test de parité clé Python↔Rust : un spot résolu par le générateur Rust est retrouvé par le lookup Python live ; (h) `blueprint audit` rapporte la couverture par format et bloque le go-live si < 1.0 pour le format courant ; (i) mise adverse hors tolérance de quantification (ex. 68% pot avec menu {33/66/100} et tol 2%) → refus, pas d'arrondi « au plus proche » silencieux au-delà de la tolérance.
7. `npm --prefix website run build && npm test` ; capture d'écran Tauri montrant données réelles depuis 8005 ; les 6 vues legacy affichent l'état « non disponible » proprement, sans appel externe (vérifier l'onglet réseau).

## Risques

- **Couverture blueprint** : tout l'équilibre de la stratégie tient dans la matrice de coverage. Si elle est trop étroite, le bot passera son temps en « no_blueprint » (inactif). Risque mitigé par la phase 0.6.6 (télémétrie de misses pour enrichir la matrice à l'itération suivante).
- **Parité de clé Python↔Rust** : tout écart de normalisation (ordre des actions, rounding des mises, casse des ranges) casse les lookups. Le test de parité (validation 6g) est bloquant.
- La queue de décision change la sémantique temporelle des tests existants du gate → adapter les fixtures ; risque de régression du debounce si la publication du snapshot court-circuite la stabilisation 0.12 s.
- `spawn_blocking` exige `PostFlopGame: Send` (vrai : instance par solve, CFR sans état global partagé).
- Le recâblage des vues legacy dépendra de données que le runtime V2 n'expose pas encore (charts historiques) → certaines vues resteront désactivées, c'est assumé.
- MCCFR échantillonné ne converge qu'en espérance : pour l'exigence « exact », le seuil `converged` multiway doit être mesuré par BR exhaustif sur l'arbre échantillonné, pas par la variance d'échantillonnage.

## Décisions tranchées / ouvertes

**Tranchées :**
- « Zéro approximation » = ε ≈ 0.1% du pot mesuré par best-response exhaustif + **refus total d'agir si non atteint** (décidé 2026-08-29). Pas d'énumération exhaustive naïve (infaisable multiway/preflop), pas de solve heuristique.
- **Mode blueprint** (décidé 2026-08-29) : le solve est 100% offline, à convergence ε ; le live est **look-up only**. Tout spot absent du blueprint ⇒ aucune action. Pas de solve en ligne.
- **Tous les formats supportés** (décidé 2026-08-29) avec couverture par étages : HU complet, spins préflop complet + postflop restreint, 6-max préflop tractable + postflop HU-only ; tout le reste = refus. Une seule quantification tolérée : mises adverses arrondies au menu le plus proche (tol ≤ 2% pot), hors tolérance = refus.

**Ouvertes (recommandations) :**
1. **Seuil de fraîcheur de décision** pour autoriser un clic : 2 s recommandé (2× `time_budget_ms`).
2. **Sort des vues legacy web** : désactivation propre avec bannière recommandée (pas de recâblage tant que le runtime n'expose pas l'historique agrégé).
3. **`max_wallclock_s` offline** par spot : 600 s rayon raisonnable pour heads-up postflop, à laisser paramétrable.
4. ~~**Tolérance exacte de quantification des mises adverses**~~ → remplacée par **Phase 0.7** : décision fondée sur les mesures (télémétrie live + étude solver du coût d'abstraction), valeur provisoire ±2% pot ; la littérature citée (AAAI 2011, AAMAS 2011, Science 2017) doit être re-sourcée avec un accès web fonctionnel avant d'être considérée validée.
