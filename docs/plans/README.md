# Plans d'architecture — copies versionnées

Ces plans ont été écrits hors dépôt, dans `.kilo/plans/` (ignoré par git). La constitution §IX exige qu'ils vivent dans le dépôt : ces copies sont versionnées, statut daté en tête, contenu d'origine préservé.

Un plan est un **document daté**, pas une documentation vivante : ses chemins et numéros de ligne sont ceux du moment où il a été écrit. Pour l'état courant, voir [`docs/ETAT_DES_LIEUX_2026-12-01.md`](../ETAT_DES_LIEUX_2026-12-01.md).

| Plan | Statut (vérifié 2026-12-01) | Sujet | Renvoi |
|---|---|---|---|
| [`1787680949274-refacto-tests-campagne.md`](1787680949274-refacto-tests-campagne.md) | **Exécuté** | Découpe des trois monolithes, couverture, ruff complet | `docs/PLANS_REGISTRY.md` |
| [`1787729447861-humanisation-execution.md`](1787729447861-humanisation-execution.md) | **Exécuté** | Humanisation de l'exécution, crochet HID | `docs/hid_bridge.md` |
| [`1787729676840-refonte-moteur-probabiliste.md`](1787729676840-refonte-moteur-probabiliste.md) | **Exécuté** | Refonte P0–P5 du solveur | `docs/AUDIT_P0-P5_SYNTHESIS.md` |
| [`1787732851974-audit-vision-fiabilisation-multitable.md`](1787732851974-audit-vision-fiabilisation-multitable.md) | **Partiel** | Vision + multi-table | specs `005`, `010` |
| [`1787955589521-audit-complet-solver-vision-web.md`](1787955589521-audit-complet-solver-vision-web.md) | **Partiel** | Audit complet solver/vision/web | à recaler |
| [`1788252732821-repo-hygiene-cleanup.md`](1788252732821-repo-hygiene-cleanup.md) | **Non exécuté** | Hygiène du dépôt, consolidation `doc/` | spec `019-repo-hygiene` (à écrire) |

## Règle

Un nouveau plan s'écrit directement dans `docs/plans/` (ou en spec SpecKit s'il s'agit d'une fonctionnalité). Un plan de `.kilo/plans/` modifié doit être re-copié ici dans le même commit.
