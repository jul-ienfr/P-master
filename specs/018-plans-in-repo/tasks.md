# Tasks: Versionner les plans dans le dépôt

**Input**: `specs/018-plans-in-repo/spec.md`
**Prerequisites**: spec `015` (constat), constitution §IX

## Phase 1: Copie et statut

- [x] T001 Copier les six plans de `.kilo/plans/` vers `docs/plans/`, contenu préservé (748 lignes au total).
- [x] T002 Ajouter en tête de chaque copie un bloc de statut daté (exécuté / partiel / non exécuté) et son renvoi.
- [x] T003 Créer `docs/plans/README.md` : index des six plans avec statut, sujet et renvoi.
- [x] T004 Mettre à jour `docs/PLANS_REGISTRY.md` : pointe vers `docs/plans/`, §IX satisfaite.
- [x] T005 Corriger la collision de numéro : le plan d'hygiène renvoyait à une spec `016` déjà prise par le bankroll ; il renvoie désormais à `019-repo-hygiene`.

## Phase 2: Validation

- [x] T006 Vérifier que chaque plan porte son statut en tête (`head -8` sur les six).
- [x] T007 Vérifier la concordance index ↔ registre : mêmes six plans, mêmes statuts.
- [x] T008 `pytest -q` et `ruff check` : verts (aucun fichier de code touché).

## Critère de fin

- [x] Six plans versionnés dans `docs/plans/`.
- [x] Chaque plan porte son statut daté.
- [x] L'index et le registre concordent.
- [x] Aucun fichier de `src/` modifié ; `pytest` et `ruff` verts.