# Tasks: Chaîne OCR hybride réellement fonctionnelle

**Input**: `specs/017-ocr-hybrid-functional/spec.md`
**Prerequisites**: specs `005` et `010` (adaptateurs et politique OCR)

## Phase 1: Constat

- [x] T001 Vérifier les deux voies de lecture du pot : `NumericReader` (validateur + consensus + quarantaine) et un fallback `amount_ocr` brut dans `_try_update_cached_fast_pot`.
- [x] T002 Vérifier la persistance du pot entre mains : `last_pot_value` initialisé une fois (`src/main.py`), jamais remis à zéro.
- [x] T003 Vérifier la clé de quarantaine du stack : builder écrit `metadata["stack_ocr"]`, tracker lit `metadata["ocr"]["stack"]`.

## Phase 2: Implémentation

- [x] T004 [US1] `src/runtime/frame_pipeline.py` : le fallback du pot passe par `NumericReader.read_amount(...)` — plus aucune lecture brute sans validateur ni consensus.
- [x] T005 [US2] `src/bot/table_tracker.py` : `reset_for_new_hand()` remet `controller.last_pot_value = 0.0` et `controller.last_pot_crop = None`, pour que le validateur anti-chute n'oppose pas le pot de la main précédente au pot de blindes de la nouvelle.
- [x] T006 [US3] `src/bot/table_tracker.py` : lecture de `metadata["stack_ocr"]` en priorité, repli sur `metadata["ocr"]["stack"]` — la quarantaine de stack est désormais consommée.

## Phase 3: Validation

- [x] T007 `ruff check src/runtime/frame_pipeline.py src/bot/table_tracker.py` : vert.
- [x] T008 `pytest tests/test_frame_pipeline.py tests/test_table_tracker.py` : vert (les deux chemins de pot restent couverts).
- [x] T009 Test dédié : `tests/test_ocr_pot_pipeline.py` — une valeur que le validateur rejette (chute > 50 %) n'est pas promue par le repli ; une valeur plausible passe par `NumericReader` ; sans moteur, aucune valeur n'est fabriquée.
- [x] T010 Test dédié : `reset_for_new_hand()` remet `last_pot_value` à 0 et vide le crop ; un petit pot de blindes est accepté après reset et rejeté sans reset.

## Critère de fin

- [x] Aucun chemin de lecture du pot ne contourne `NumericReader`.
- [x] Le pot n'est plus figé sur la main précédente.
- [x] La quarantaine de stack OCR est consommée par le tracker.
- [x] `ruff` et tests des modules touchés verts.
- [x] Tests de non-régression dédiés (T009, T010) : 5 tests.
