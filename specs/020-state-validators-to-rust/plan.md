# Implementation Plan: Validateurs d'état et porte d'action en Rust

**Branch**: `020-state-validators-to-rust` | **Date**: 2026-12-02 | **Spec**: `specs/020-state-validators-to-rust/spec.md`

## Summary

Porter en Rust la décision de la porte d'action, la validation d'état et sept règles pures du `SanityChecker`, avec parité sur corpus figé. Le Rust renvoie des codes de motif ; le Python garde les messages, les contextes, le journal et le callback.

## Technical Context

**Language/Version**: Rust stable (edition 2021) + Python 3.11
**Primary Dependencies**: `pyo3` 0.29 (déjà présent)
**Storage**: `tests/fixtures/state_parity_corpus.json`
**Testing**: `cargo test`, `pytest`
**Constraints**: comportement observable identique ; le repli Python reste
**Scale/Scope**: 1 module Rust (~450 l.), 1 générateur, 1 fixture, 1 test de parité

## Ordre d'exécution (leçon de la spec 019)

1. **Refactor Python d'abord**, sans changer le comportement : extraire le corps de `evaluate_action_gate` dans `_gate_python` (retourne `allowed, status, codes, confidence`) et le formateur public qui reconstruit les `GateReason`. Les tests existants doivent rester verts **avant** toute ligne de Rust : c'est la preuve que le refactor est neutre.
2. **Générer le corpus depuis les méthodes `_*_python`**, jamais depuis les méthodes publiques (qui délégueront).
3. **Porter en Rust**, brancher, puis vérifier la parité.

L'inverse produit un corpus qui photographie l'implémentation Rust au lieu du comportement Python — la falsification devient alors aveugle.

## Structure du code

```
src/state_validation.rs                  # NOUVEAU
python_bindings/src/lib.rs               # + 9 pyfunctions
src/bot/sanity_checker.py                # délégation + repli _*_python
src/runtime/poker_state_validator.py     # délégation + repli _validate_python
scripts/build_state_parity_corpus.py     # NOUVEAU — corpus figé
tests/fixtures/state_parity_corpus.json  # NOUVEAU
tests/test_state_parity.py               # NOUVEAU
docs/rust-migration-ledger.md            # mis à jour
```

## Décisions d'architecture

1. **Codes, pas de phrases, côté Rust.** Le contexte d'un motif dépend d'objets Python (listes, dicts) ; le laisser en Python évite de sérialiser et supprime tout risque de divergence de formatage.
2. **`max_pot_allowed` en paramètre.** La valeur (200 000) est une borne d'exploitation, pas une règle de poker : elle reste réglable côté Python.
3. **Les fonctions à état restent en Python.** `validate_pot_evolution` et `validate_stack_read` mutent des compteurs et des horodatages. Les porter demanderait de descendre cet état en Rust : hors périmètre, et le registre le dit.
4. **La coercition des entrées reste en Python.** Un pot non numérique est traduit en « absence » par le wrapper ; le Rust ne parse pas de chaîne.

## Risques

| Risque | Atténuation |
|---|---|
| Refactor silencieux de la porte | Tests existants exécutés avant/après, sans modification |
| Ordre des motifs différent | Le corpus compare la liste ordonnée, pas un ensemble |
| Message ou contexte altéré | Le formateur Python est testé par les tests existants (`test_sanity_checker_full.py`) |
| Repli qui pourrit | Le test de parité exerce explicitement `_gate_python` et `_validate_python` |

## Validation

1. `pytest tests/test_sanity_checker.py tests/test_sanity_checker_full.py -q` après refactor, avant portage.
2. `cargo test --lib state_validation`.
3. `pytest tests/test_state_parity.py -q` (natif + repli).
4. Falsification : modifier un seuil Rust (0,45 → 0,46), relancer, échec attendu ; restaurer.
5. `pytest -q -m "not integration"`, `ruff`, `clippy`, `fmt`.
6. CI verte sur le commit poussé.
