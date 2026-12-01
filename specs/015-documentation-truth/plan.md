# Implementation Plan: Vérité documentaire — aligner specs, plans et code

**Branch**: `015-documentation-truth` | **Date**: 2026-12-01 | **Spec**: `specs/015-documentation-truth/spec.md`

## Summary

Aligner la documentation sur le code mesuré le 2026-12-01 : statuts de spec, cases de tâches, tableau du programme, README, registre de migration, et un état des lieux daté qui devient la référence. Aucune ligne de `src/` n'est touchée : c'est une spec de documentation, et son succès se mesure par la vérifiabilité de chaque affirmation.

## Technical Context

**Language/Version**: Markdown uniquement
**Primary Dependencies**: aucune
**Storage**: documents versionnés dans `docs/`, `specs/`, `README.md`
**Testing**: vérification par commande (`pytest`, `ruff`, `cargo test`, greps, gates) — les preuves sont citées, pas crues
**Target Platform**: n/a
**Project Type**: documentation et traçabilité
**Performance Goals**: n/a
**Constraints**: zéro modification de `src/`, zéro modification de comportement ; toute affirmation porte un fichier:ligne ou une commande
**Scale/Scope**: 11 dossiers de spec, 1 audit, 1 README, 1 registre de migration, 1 état des lieux, 6 plans hors dépôt

## Constitution Check

| Principe | Vérification |
|---|---|
| I. Vérité scientifique | Chaque chiffre de l'état des lieux est mesuré le jour du document, avec sa commande ; les chiffres hérités sont datés et attribués |
| II. Rust-first | Sans objet — aucun calcul déplacé |
| III. Latence et reproductibilité | Les chiffres de latence sont cités avec leur date et leur machine, jamais présentés comme actuels sans mesure |
| IV. Fail-closed | Une affirmation sans preuve est retirée ou marquée « non vérifié », jamais laissée telle quelle |
| V. Modularité | L'état des lieux est un document autonome ; les statuts vivent dans leur spec |
| VI. Test-first | Sans objet pour du markdown ; la « preuve » joue le rôle du test : une affirmation sans preuve échoue la relecture |
| IX. Source unique de vérité | C'est l'objet même de la spec : la doc décrit l'état réel, et les plans hors dépôt sont repérés |

## Project Structure

```
specs/015-documentation-truth/
├── spec.md          # ce que « cohérent » veut dire, mesurablement
├── plan.md          # ce fichier
├── tasks.md         # tâches ordonnées
└── audit.md         # tableau des écarts : affirmation → réalité vérifiée → correctif

docs/ETAT_DES_LIEUX_2026-12-01.md   # état daté, chiffres + commandes
```

## Phase 0 — Mesure (avant toute écriture)

Les chiffres de référence sont ceux mesurés le 2026-12-01 sur `f1197c3` :

| Mesure | Valeur | Commande |
|---|---|---|
| Tests Python (hors `integration`) | 1 447 passés, 4 ignorés | `pytest -q -m "not integration"` |
| Test intégration WGC | 1 échec local (fenêtre VS Code absente) | `pytest tests/test_wgc_real_capture`… |
| Tests Rust lib | 82 passés, 4 ignorés | `cargo test --lib` |
| Couverture globale | 58 % | `pytest --cov=src --cov=poker` |
| Couverture `src/` | 84 % | `coverage report --include="src/*"` |
| `ruff` | vert | `ruff check src tests scripts poker/tools` |
| Gate exploitabilité | OK, écarts nuls | `python scripts/check_exploitability_gate.py` |
| Gate performance | OK, 0 fallback | `python scripts/check_perf_gate.py` |
| Tests spec 014 | 10 passés, 32,3 s | `pytest tests/test_end_to_end_replay.py` |

## Phase 1 — Statuts de spec (FR-001, FR-002)

| Spec | Statut actuel | Statut réel | Preuve |
|---|---|---|---|
| `000-programme-v1` | Draft | Cadre, ouverte | document de programme, pas une implémentation |
| `001-gto-hero-range` | Clôturée | inchangé | `tasks.md` complet |
| `002-runtime-n-way` | Clôturée | inchangé | `tasks.md` complet |
| `004-bankroll-risk` | Livrée | Livrée **avec réserve** : moteur non branché | voir Phase 2 |
| `005-vision-multi-site` | **En cours** | Livrée (20/11) | `tasks.md` 33/33 cochées, `SITE_ADAPTERS` présent |
| `008-observability-slo` | **En cours** | Livrée (20/11), 5 critères de fin non cochés | `tasks.md` 23/23, tests 37 verts |
| `010-vision-ocr-policy` | **En cours** | Livrée (20/11) | `tasks.md` 31/31, `ocr_policy.py` présent |
| `011-scientific-validity` | Livrée | inchangé | |
| `012-cfr-hyperparameter-schedules` | **Draft** | Livrée (20/11) | `tasks.md` 37/37, `cfr_schedule_benchmark.json` daté |
| `013-exploitability-gate` | **En cours** | Livrée (20/11) | `tasks.md` 18/18, gate vert en local et en CI |
| `014-end-to-end-replay` | **En cours**, 0/18 cochées | Livrée (20/11) | 10 tests verts, commit `f1197c3` — **non poussé** |

## Phase 2 — Affirmations de câblage (FR-003)

Écart principal, vérifié : `SessionManager` (et donc le moteur de bankroll) n'a **aucun importateur** dans `src/`.

```
$ grep -rn "session_manager\|SessionManager" src/ --include=*.py
src/bot/session_manager.py:23:class SessionManager:      ← la définition seule
$ grep -rn "from src.bot import bankroll\|import bankroll" src/ --include=*.py
src/bot/bankroll.py, src/bot/session_manager.py          ← le module s'importe lui-même
```

L'audit §3.5 et la fiche F-07 écrivent « il est désormais branché sur le moteur Rust ». Correctif : dire « moteur livré et testé ; branchement runtime non fait — aucune limite de session n'est appliquée par la boucle de décision ». La preuve que la boucle n'applique aucune limite : `grep -rn "stop_loss\|max_session_hours\|max_hands_per_day" src/ --include=*.py` ne retourne que `session_manager.py` et `bankroll.py`.

## Phase 3 — Tableau du programme et README (FR-004, FR-005)

- Retirer `003-scientific-validity` du tableau §9 (dossier absent ; `011` est la spec réelle) et corriger les renvois `spec 003` dans `001`, `002`, `004`.
- Ajouter `012` et `014` au tableau.
- Distinguer « spec écrite » de « backlog sans spec » pour `006`, `007`, `009`.
- README : retirer « Qt et TensorFlow » (absents de `pyproject.toml`), corriger « multi-way non géré » (MCCFR 3–6 livré, spec `002`), corriger la phrase sur les profils de table (PokerStars + PartyPoker versionnés, GGPoker non présent dans l'arbre).

## Phase 4 — Plans hors dépôt (FR-007)

Les six plans `.kilo/plans/*.md` sont ignorés par git (`.gitignore:48`) donc non versionnés. Statut vérifié de chacun :

| Plan | Statut vérifié le 2026-12-01 |
|---|---|
| `refacto-tests-campagne` | **exécuté** — `src/main.py` 836 l. (cible < 800, proche), `detector.py` 549 l., `server.py` 354 l. ; ruff complet en gate CI |
| `humanisation-execution` | **exécuté** — `src/bot/humanization.py` + `test_humanization.py` ; crochet HID = config + doc seulement, `docs/hid_bridge.md` présent |
| `refonte-moteur-probabiliste` | **exécuté** — synthèse `docs/AUDIT_P0-P5_SYNTHESIS.md` |
| `audit-vision-fiabilisation-multitable` | **partiel** — multi-table livré (`multi_table_loop.py`, câblé dans `main.py:356`) ; fiabilisation vision couverte par `005`/`010` |
| `audit-complet-solver-vision-web` | **partiel** — suivi interne daté 2026-09-03, postérieur aux specs `001`–`014` |
| `repo-hygiene-cleanup` | **non exécuté** — `doc/` intact (19 fichiers), pas de `docs/assets/`, pas de `archive/doc/`, `.gitignore` non renforcé |

Le registre (`docs/PLANS_REGISTRY.md`) enregistre ce constat. La migration des plans dans le dépôt est un travail à planifier, pas exécuté ici.

## Phase 5 — État des lieux (FR-006)

`docs/ETAT_DES_LIEUX_2026-12-01.md` : statut par spec, chiffres mesurés avec commandes, écarts doc/code, restes ouverts, et ce qui n'a pas été vérifié.

## Validation

1. Chaque statut de spec re-vérifié par la commande de preuve citée.
2. Chaque « branché » de la doc re-vérifié par grep d'importateur.
3. `pytest -q -m "not integration"`, `ruff check`, `cargo test --lib` verts — non-régression par absence de modification de `src/`.
4. `git diff --stat` ne contient aucun fichier de `src/`.

## Risques

- **Marquer « Livrée » une spec dont un critère reste ouvert.** Atténuation : le reste ouvert est écrit dans la même ligne que le statut, jamais séparément.
- **Recopier des chiffres hérités comme s'ils étaient actuels.** Atténuation : chaque chiffre de l'état des lieux porte sa date et sa commande.
- **Croire le branchement corrigé.** Cette spec le documente, elle ne le corrige pas : c'est une spec séparée à écrire si l'opérateur veut des limites de session actives.
