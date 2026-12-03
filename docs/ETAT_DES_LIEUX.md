# État des lieux

> **Document vivant.** Chaque chiffre ci-dessous est celui d'une commande exécutée le jour de la dernière mise à jour ; les commandes sont citées pour qu'il soit reproductible. Dernière mesure : 2026-12-03.

## Commandes de référence

| Mesure | Résultat | Commande |
|---|---:|---|
| Tests Python hors intégration | **6 551 passés, 10 ignorés, 2 désélectionnés** (342,7 s) | `.\.venv\Scripts\python.exe -m pytest -q -m "not integration"` |
| Test intégration WGC réel | **1 échec local** : `test_wgc_real_smoke_local` — aucune fenêtre VS Code capturable dans la session courante | `pytest tests/test_wgc_real_capture_orchestrator.py -k wgc_real_smoke_local` |
| Tests Rust (`lib`) | **108 passés, 4 ignorés** | `cargo test --lib` |
| Couverture globale (`src` + `poker`) | **59 %** (30 475 stmts, 12 480 miss) | `pytest -q -m "not integration" --cov=src --cov=poker --cov-report=term` |
| Couverture `src/` seul | **84 %** (20 555 stmts, 3 347 miss) | `coverage report --include="src/*"` |
| Ruff | **vert** | `.\.venv\Scripts\python.exe -m ruff check src tests scripts poker/tools` |
| Gate exploitabilité | **OK** — 3 spots, écarts nuls vs baseline | `.\.venv\Scripts\python.exe scripts/check_exploitability_gate.py` |
| Gate performance | **OK** — 0 fallback, 0 timeout ; backends `native_solver, preflop_precomputed, multiway_mccfr` | `.\.venv\Scripts\python.exe scripts/check_perf_gate.py` |
| Rejeu end-to-end spec 014 | **10 passés** (32,3 s) | `.\.venv\Scripts\python.exe -m pytest tests/test_end_to_end_replay.py -q` |

## CI distante

Dernier commit poussé : `b33e9b6` — workflows Python CI, Rust, Refonte V2 verts (2026-11-20). Le HEAD local `f1197c3` (`feat: spec 014 — end-to-end replay suite`) est **non poussé** : aucune CI ne l'a validé.

## Statut des specs

| Spec | Statut | Preuve | Reste ouvert |
|---|---|---|---|
| `000-programme-v1` | Cadre | document de programme | programme ouvert par nature |
| `001-gto-hero-range` | Clôturée | `tasks.md` complet, V1 livrée | — |
| `002-runtime-n-way` | Clôturée | `tasks.md` complet, MCCFR 3–6 câblé | — |
| `004-bankroll-risk` | Livrée, **branchée le 01/12** | `src/bot/bankroll.py`, `session_manager.py`, `RuntimeLoop._check_session_limits` | Limites actives (spec `016`) ; grandeur suivie = stack héros, pas un solde de compte |
| `005-vision-multi-site` | Livrée (20/11/2026) | 33/33 tâches, `src/vision/site_adapter.py` | captures réelles multi-room non fournies |
| `008-observability-slo` | Livrée (20/11/2026) | 23/23 tâches, 37 tests verts | collecte SLO sur campagne réelle |
| `010-vision-ocr-policy` | Livrée (20/11/2026) | 31/31 tâches, `src/vision/ocr_policy.py` | campagne OCR terrain |
| `011-scientific-validity` | Livrée | `tasks.md` complet, golden, audit | — |
| `012-cfr-hyperparameter-schedules` | Livrée (20/11/2026) | 37/37 tâches, `research/results/cfr_schedule_benchmark.json` | — |
| `013-exploitability-gate` | Livrée (20/11/2026) | 18/18 tâches, gate vert local+CI | — |
| `014-end-to-end-replay` | Livrée (20/11/2026) | 10 tests verts, 4 scénarios + `suite.json`, 32,3 s | CI distante à confirmer |
| `015-documentation-truth` | Livrée (01/12/2026) | statuts de spec, audit, README, `PLANS_REGISTRY` | — |
| `016-bankroll-runtime-integration` | Livrée (01/12/2026) | `SessionManager` branché ; 74 tests des modules touchés | test dédié du déclencheur (T014) |
| `017-ocr-hybrid-functional` | Livrée (01/12/2026) | fallback pot via `NumericReader`, reset pot par main, quarantaine stack consommée | tests dédiés (T009, T010) |
| `018-plans-in-repo` | Livrée (01/12/2026) | 6 plans versionnés dans `docs/plans/`, index et registre concordants | migration des copies depuis `.kilo/` reste manuelle |
| `019-strategy-core-to-rust` | Livrée (02/12/2026) | `src/range_update.rs`, `src/action_policy.rs`, 3 536 cas de parité (1 868 + 108 + 1 560), falsification rejouée | état canonique (spec `020` à écrire), vision, clé de cache |
| `020-state-validators-to-rust` | Livrée (02/12/2026) | `src/state_validation.rs`, 1 193 cas de parité, falsification rejouée | réconciliation de pot et quarantaine de stack (état mutable) |
| `021-input-injection-bas-niveau` | Phases 1–8 livrées (02/12/2026) | 51/54 tâches, `src/bot/input/`, firmware `firmware/pico_hid/` (non compilé), `evidence/input_comparison_2026-12-02.json` | D4 (conformité), compilation/flash firmware, HIL, multi-écran réel |

Backlog sans spec écrite : `006` (profilage adaptatif), `007` (LLM coach), `009` (poker live caméras).

## Écarts documentaires corrigés par cette mise à jour

| Écart | Correctif |
|---|---|
| F-07 / audit §3.5 affirmaient `SessionManager` branché | Corrigé : moteur livré, branchement runtime absent |
| Audit §9 listait `003-scientific-validity` (dossier inexistant) | Retiré ; renvois `003` → `011` |
| Audit §9 omettait `012`, `014` | Ajoutés |
| README citait Qt/TensorFlow comme dépendances lourdes | Retirés (absents de `pyproject.toml`) |
| README disait « multi-way non géré par le solver Rust » | Corrigé : MCCFR 3–6 livré (spec 002) |
| README disait « Card recognition still relies on template matching / card-specific recognition, not generic OCR » sans nuance | Nuancé : reconnaissance hybride — détection YOLO + fallback template par carte, et RapidOCR (fallback Tesseract/Doctr optionnel) pour les montants (spec 010) |
| README disait « bundled table profiles for PokerStars, PartyPoker and GGPoker » | Corrigé : profils versionnés PokerStars + PartyPoker ; adaptateurs du runtime moderne PokerStars + Winamax (`src/vision/site_adapter.py`, `bot.site_profiles`) ; GGPoker absent de l'arbre |
| 6 plans `.kilo/plans/` ignorés par git, non référencés | `docs/PLANS_REGISTRY.md` créé |

## Écarts réels (produit / runtime)

| Écart | Impact | Preuve |
|---|---|---|
| ~~`SessionManager` non câblé~~ — **corrigé le 01/12/2026 (spec `016`)** | limites de bankroll actives dans la boucle | `src/main.py` instancie `SessionManager` ; `src/runtime/loop.py` : `_sync_session_bankroll`, `_check_session_limits` |
| ~~HEAD `f1197c3` non poussé~~ — **poussé le 01/12/2026** | CI distante à confirmer | `git log origin/main..HEAD` |
| Test WGC réel échoue en local | pas une régression produit ; dépend d'une fenêtre VS Code visible | skip/échec attendu hors session graphique |
| Plans `.kilo/` hors dépôt | connaissance de plan non versionnée (§IX) | `.gitignore` ignore `.kilo/` |

## Non vérifié / hors portée de cette mesure

- Session live play-money avec pipeline vision complet.
- Campagne SLO de 30 sessions (critère de fin spec 008).
- Campagne OCR terrain multi-salles (spec 005/010).
- Smoke runtime GUI réel sur la machine cible avec table ouverte.
- Build web `npm run build/test` (non exécuté).
- CI du commit `f1197c3` (non poussé).

## Verdict

Le noyau solveur, les gates, la suite de tests et le lint sont verts à la date du document. La documentation était en retard sur le code sur les statuts de spec et sur un point factuel important : le moteur de bankroll/session existe mais n'est pas branché. **Mise à jour du 01/12/2026 (soir)** : le branchement runtime est livré (specs `016` et `017`) — limites de bankroll actives dans la boucle, chaîne OCR sans chemin non validé. Suite complète : **6 551 passés, 10 ignorés** (mesure du 2026-12-03).
