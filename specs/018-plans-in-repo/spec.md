# Feature Specification: Versionner les plans dans le dépôt

**Feature Branch**: `018-plans-in-repo`

**Created**: 2026-12-01

**Status**: Livrée (2026-12-01) — `tasks.md` 12/12 cochées, 6/6 critères de fin. Six plans versionnés dans `docs/plans/` avec statut daté, index et registre concordants. Corrigé le 2026-12-03 : le statut était resté « En cours » alors que la livraison était faite.

**Input**: Constitution §IX — « Les plans, specs, tâches et décisions d'architecture vivent dans le dépôt et sont versionnés avec le code. » Constat de la spec `015` : six plans vivent dans `.kilo/plans/`, ignoré par git (`.gitignore:48`).

## Contexte

`docs/PLANS_REGISTRY.md` recense six plans d'architecture avec leur statut d'exécution vérifié, mais les plans eux-mêmes ne sont **pas dans le dépôt** : `.kilo/` est ignoré. Conséquences concrètes :

1. Un clone neuf ne contient aucune de ces décisions d'architecture — seuls les résumés du registre.
2. Le raisonnement derrière une implémentation (pourquoi un module séparé plutôt qu'une généralisation, quelles alternatives ont été écartées) est perdu au premier nettoyage du dossier de travail.
3. La constitution §IX est violée alors que le projet la cite comme loi.

Les six plans :

| Plan | Taille | Statut vérifié (2026-12-01) |
|---|---|---|
| `1787680949274-refacto-tests-campagne` | 83 l. | Exécuté |
| `1787729447861-humanisation-execution` | 106 l. | Exécuté |
| `1787729676840-refonte-moteur-probabiliste` | 81 l. | Exécuté |
| `1787732851974-audit-vision-fiabilisation-multitable` | 134 l. | Partiel |
| `1787955589521-audit-complet-solver-vision-web` | 263 l. | Partiel |
| `1788252732821-repo-hygiene-cleanup` | 81 l. | Non exécuté |

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Retrouver une décision d'architecture dans un clone neuf (Priority: P1)

En tant que mainteneur, je veux lire le raisonnement complet d'un plan depuis le dépôt, afin de comprendre pourquoi le code est ainsi sans dépendre d'un dossier de travail local.

**Independent Test**: `git clone` dans un répertoire vide, puis lecture de `docs/plans/` — les six plans sont présents, avec leur statut.

**Acceptance Scenarios**:

1. **Given** un clone neuf, **When** on ouvre `docs/plans/README.md`, **Then** les six plans y sont indexés avec leur statut et leur date.
2. **Given** l'un des six plans, **When** on l'ouvre, **Then** son contenu est identique à l'original et son statut d'exécution est en tête de fichier.

---

### User Story 2 - Distinguer un plan exécuté d'un plan vivant (Priority: P1)

En tant que mainteneur, je veux qu'un plan non exécuté soit clairement identifiable, afin de ne pas le lire comme un historique clos.

**Acceptance Scenarios**:

1. **Given** `repo-hygiene-cleanup`, **When** on l'ouvre, **Then** il est marqué « non exécuté » et renvoie à la spec qui le portera.
2. **Given** un plan exécuté, **When** on l'ouvre, **Then** il renvoie à la synthèse ou au commit qui le clôt.

### Edge Cases

- Un plan contient des chemins ou numéros de ligne périmés : son statut le dit, et son contenu n'est pas « corrigé » rétroactivement — un plan est un document daté, pas une doc vivante.
- Un plan duplique une spec : la spec est la source de vérité ; le plan garde son statut et renvoie à la spec.

## Requirements *(mandatory)*

- **FR-001** : Les six plans MUST être copiés dans `docs/plans/`, contenu d'origine préservé.
- **FR-002** : Chaque copie MUST porter en tête un bloc de statut daté (exécuté / partiel / non exécuté) et le renvoi vers la spec ou la synthèse correspondante.
- **FR-003** : `docs/plans/README.md` MUST indexer les six plans avec statut, date de vérification et cible.
- **FR-004** : `docs/PLANS_REGISTRY.md` MUST pointer vers `docs/plans/` et rester la vue d'ensemble.
- **FR-005** : Aucun fichier de `src/` MUST être modifié.

## Success Criteria *(mandatory)*

- **SC-001** : Six plans présents dans `docs/plans/`, un clone neuf les contient.
- **SC-002** : Chaque plan porte son statut daté.
- **SC-003** : L'index et le registre concordent (mêmes six plans, mêmes statuts).
- **SC-004** : `pytest` et `ruff` restent verts ; `git status` propre après commit.

## Assumptions

- Les plans originaux restent dans `.kilo/plans/` (dossier de travail) ; le dépôt en garde une copie versionnée.
- `repo-hygiene-cleanup` n'est pas exécuté par cette spec : il est seulement versionné et rattaché à une spec future.
