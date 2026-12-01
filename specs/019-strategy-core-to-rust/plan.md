# Implementation Plan: Porter en Rust les calculs stratégiques bornés

**Branch**: `019-strategy-core-to-rust` | **Date**: 2026-12-01 | **Spec**: `specs/019-strategy-core-to-rust/spec.md`

## Summary

Porter deux unités de calcul pur en Rust, avec parité vérifiée sur fixture : le resserrement bayésien des ranges (`range_updater.py`, 135 l.) et la politique d'action (`_normalize_solver_action` + `_select_exploit_action`). Le Python garde un repli identique ; un test de parité compare les deux sur un corpus figé. Le registre est mis à jour, et les trois composants non portables sont explicitement documentés comme tels.

## Technical Context

**Language/Version**: Rust stable (edition 2021) + Python 3.11
**Primary Dependencies**: `pyo3` 0.29 (déjà présent dans `python_bindings/`), aucune nouvelle dépendance
**Storage**: fixture JSON versionnée `tests/fixtures/strategy_parity_corpus.json`
**Testing**: `cargo test` (tests unitaires Rust), `pytest` (parité et non-régression)
**Target Platform**: Windows en exécution, Windows en CI
**Project Type**: bibliothèque de calcul + binding PyO3
**Performance Goals**: aucune régression mesurable ; ces calculs ne dominent pas la latence (le solveur domine)
**Constraints**: aucune modification de comportement observable ; le repli Python reste disponible quand le natif est absent
**Scale/Scope**: 2 modules Rust (~350 l.), 2 wrappers Python, 1 fixture, 1 test de parité

## Constitution Check

| Principe | Vérification |
|---|---|
| I. Vérité scientifique | La parité est mesurée sur un corpus figé, puis falsifiée : modifier un coefficient d'un côté doit faire échouer le test |
| II. Rust-first | C'est l'application directe ; les composants non portables sont justifiés au registre plutôt que laissés implicites |
| III. Latence et reproductibilité | Le calcul Rust est déterministe et sans horloge ; aucune allocation pilotée par le temps |
| IV. Fail-closed | Une range vide ne devient jamais une action : le repli est le même dans les deux langages, et le test de parité le vérifie |
| V. Modularité | Deux modules Rust autonomes, deux fonctions PyO3 ; aucun couplage au runtime Python |
| VI. Test-first, parité | Tests Rust et test de parité écrits avant le wrapper ; falsification exigée par SC-004 |
| IX. Source unique | Après bascule, une seule implémentation active ; le repli Python est une voie de secours documentée, pas une seconde source |

## Structure du code

```
src/range_update.rs              # NOUVEAU — combo_strength, taper, classify
src/action_policy.rs             # NOUVEAU — normalize_action, select_action
src/lib.rs                       # + pub mod range_update, action_policy (feature-gated si besoin)
python_bindings/src/lib.rs       # + 4 pyfunctions
src/bot/range_updater.py         # délègue au natif, repli Python conservé
src/bot/decision_maker.py        # délègue la sélection au natif
tests/fixtures/strategy_parity_corpus.json   # NOUVEAU — corpus figé
tests/test_strategy_parity.py    # NOUVEAU — parité + falsification
docs/rust-migration-ledger.md    # mis à jour
```

## Décisions d'architecture

1. **Le repli Python reste.** Le supprimer ferait du natif un point de panne unique : sans extension, le bot ne pourrait plus plier une range. Le repli ne devient pas une seconde source de vérité parce qu'il est **prouvé identique** par le test de parité (SC-001) et falsifiable (SC-004).
2. **La fixture est générée depuis le Python actuel, une fois.** Elle photographie le comportement à porter ; elle n'est pas mise à jour à chaque changement de formule. Un changement de formule doit faire échouer la parité, c'est le but.
3. **Pas de portage de la clé de cache.** Reproduire `json.dumps(sort_keys=True, default=str)` octet pour octet en Rust est un piège (ordre des clés, format des flottants) pour ~20 µs. Le registre l'écrit noir sur blanc au lieu de laisser le lecteur croire à un oubli.
4. **La sélection d'action reste pilotée par le Python pour l'ordre des arguments.** Le Rust calcule, le Python fournit les entrées : le portage ne déplace pas la collecte de données.

## Risques

| Risque | Atténuation |
|---|---|
| Divergence de formatage des nombres entre Rust et Python | Les deux côtés calculent en `f64` et la sortie de range est du texte d'items, jamais un flottant sérialisé |
| Ordre des items de range différent | La sortie préserve l'ordre de la range de base dans les deux langages — c'est testé par le corpus |
| Le repli Python diverge du Rust au fil du temps | Le test de parité s'exécute avec le natif **désactivé** pour comparer au repli, puis activé ; les deux chemins sont couverts |
| Régression sur les rejeux existants | Les tests existants (`test_range_updater.py`, `test_decision_maker.py`) ne sont pas modifiés et doivent rester verts |

## Validation

1. `cargo test --lib range_update action_policy` — tests unitaires Rust.
2. `pytest tests/test_strategy_parity.py -q` — parité Rust ↔ Python sur le corpus.
3. Falsification : modifier un coefficient dans le Rust, relancer, le test doit échouer ; restaurer.
4. `pytest -q -m "not integration"` complet.
5. `ruff check src tests scripts poker/tools`, `cargo clippy -- -D warnings`, `cargo fmt --check`.
6. CI verte sur le commit poussé.
