# Feature Specification: Vérité documentaire — aligner specs, plans et code

**Feature Branch**: `015-documentation-truth`

**Created**: 2026-12-01

**Status**: Livrée (01/12/2026) — `tasks.md` 27/27 tâches et 6/6 critères de fin cochés, preuves dans `docs/ETAT_DES_LIEUX_2026-12-01.md` ; aucun fichier de `src/` modifié, `pytest`/`ruff` verts.

**Input**: « Donne un état des lieux exact à l'instant T du projet, puis mets à jour tout pour que tout soit cohérent » — audit du 2026-12-01 sur l'arbre `f1197c3`.

## Contexte

La constitution §IX impose : « La documentation décrit l'état réel, pas l'état souhaité ; les fonctionnalités non implémentées sont marquées comme telles. » L'audit du 2026-12-01 établit que cette règle n'est plus tenue, et de trois manières distinctes :

1. **Statuts de spec périmés.** Cinq specs livrées et vérifiées portent encore `Status: En cours` ou `Draft` (`005`, `008`, `010`, `012`, `013`), et `014` est marquée `En cours` avec un `tasks.md` intégralement décoché alors que son code et ses tests existent et passent (10 tests, 32,3 s).
2. **Affirmations fausses dans l'audit.** Le constat F-07 et l'audit §3.5 déclarent que `SessionManager` est « désormais branché sur le moteur Rust ». Vérification du 2026-12-01 : **aucun** module de `src/` n'importe `session_manager` ni `bankroll` — seuls les tests les importent. Le moteur est livré et testé ; le branchement runtime n'existe pas.
3. **Tableau du programme faux.** L'audit §9 liste une spec `003-scientific-validity` « Livrée sous `011` » alors qu'aucun dossier `specs/003-*` n'existe, et n'a ni `012` ni `014`. Les specs `006`, `007`, `009` y sont « Backlog » sans dossier non plus — ce qui est honnête, mais non distingué d'une spec écrite.

À quoi s'ajoutent des périmés dans `README.md` (limites « multiway non géré », dépendances « Qt et TensorFlow » qui n'existent pas dans `pyproject.toml`) et six plans `.kilo/plans/*.md` **ignorés par git**, donc non versionnés, contre §IX (« Les plans, specs, tâches et décisions d'architecture vivent dans le dépôt et sont versionnés avec le code »).

Aucun de ces écarts ne change le comportement du produit. Tous changent ce qu'un lecteur — ou le prochain agent — croit du produit. C'est précisément la classe de défaut que la constitution interdit.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Lire un statut de spec et s'y fier (Priority: P1)

En tant que mainteneur, je veux que le `Status` de chaque spec et l'état de ses cases reflètent le code réellement présent, afin de savoir sans audit ce qui reste à faire.

**Why this priority** : c'est le point d'entrée de toute reprise du projet ; un statut faux fait perdre le travail déjà fait (`014`) ou fait croire livré ce qui ne l'est pas.

**Independent Test** : pour chaque spec, le `Status` de `spec.md` et les cases de `tasks.md` concordent avec une vérification ponctuelle du code cité en preuve.

**Acceptance Scenarios** :

1. **Given** une spec dont les tâches sont toutes cochées et dont le code existe, **When** on ouvre `spec.md`, **Then** le `Status` dit « Livrée » avec sa date et sa preuve.
2. **Given** une spec dont le code existe mais dont la documentation de clôture manque, **When** on ouvre `tasks.md`, **Then** les cases faites sont cochées avec leur preuve et les cases restantes le sont explicitement.
3. **Given** une spec non écrite, **When** on lit le tableau du programme, **Then** elle est distinguée d'une spec livrée.

---

### User Story 2 - Ne plus lire une affirmation fausse sur le câblage (Priority: P1)

En tant que mainteneur, je veux que toute affirmation « X est branché » soit vérifiable par un import ou un appel réel, afin de ne pas croire active une protection absente.

**Why this priority** : `SessionManager` est déclaré branché et ne l'est pas ; une limite de bankroll déclarée active et absente est un risque opérateur, pas une coquille.

**Independent Test** : grep d'import sur `src/` pour chaque composant déclaré « branché » ; un composant sans importateur est documenté comme non branché.

**Acceptance Scenarios** :

1. **Given** le constat F-07 et l'audit §3.5, **When** on cherche l'importateur runtime de `SessionManager`, **Then** la documentation dit qu'il n'y en a pas, et le dit comme un reste à faire.
2. **Given** le registre de migration, **When** on lit la ligne « Bankroll et risque », **Then** elle distingue le moteur livré du branchement runtime non fait.

---

### User Story 3 - Un état des lieux unique et daté (Priority: P2)

En tant qu'opérateur, je veux un document unique qui dise où en est le projet à une date donnée, avec ses preuves, afin de ne pas reconstruire cet état à chaque reprise.

**Independent Test** : le document liste, pour chaque spec, son statut, sa preuve et son reste à faire, et chaque chiffre est daté et reproductible par une commande.

**Acceptance Scenarios** :

1. **Given** l'arbre courant, **When** on lit l'état des lieux, **Then** les chiffres de tests, de couverture et de gates sont ceux mesurés le jour du document, avec la commande qui les produit.
2. **Given** un écart entre doc et code, **When** on lit l'état des lieux, **Then** il est listé avec le fichier et la ligne qui le prouvent.

---

### User Story 4 - Les plans hors SpecKit sont repérés, pas perdus (Priority: P2)

En tant que mainteneur, je veux savoir quels plans vivent hors du dépôt, afin qu'ils ne soient ni crus exécutés ni oubliés.

**Independent Test** : le registre des plans liste chaque plan `.kilo/plans/*.md`, son statut d'exécution vérifié et sa cible SpecKit.

**Acceptance Scenarios** :

1. **Given** `.kilo/plans/`, **When** on lit le registre, **Then** chaque plan y figure avec un statut vérifié et, s'il reste du travail, la spec qui le portera.

### Edge Cases

- Une spec livrée dont un critère de fin est un reste ouvert assumé (campagne non lancée, capture absente) : le statut reste « Livrée » **et** le reste ouvert est écrit dans la même ligne.
- Un test qui échoue en local pour une raison d'environnement (smoke WGC dépendant d'une fenêtre) : documenté comme tel, pas comme régression produit.
- Un commit non poussé : la CI ne l'a pas validé, et la documentation ne doit pas s'appuyer sur un run antérieur.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** : Chaque spec dont le code est livré et vérifié MUST porter `Status: Livrée` avec sa date et sa preuve.
- **FR-002** : Chaque case de `tasks.md` MUST refléter la réalité, avec la preuve (fichier, ligne, test, artefact) pour les cases cochées.
- **FR-003** : Toute affirmation « branché / câblé / actif » MUST être vérifiable par un import ou un appel réel dans `src/`, ou MUST être corrigée en « livré, non branché ».
- **FR-004** : Le tableau du programme (audit §9) MUST ne lister que des specs existantes, avec leur statut réel.
- **FR-005** : Le README MUST ne citer que des dépendances et des limites réelles.
- **FR-006** : Un état des lieux daté MUST exister et contenir, pour chaque chiffre, la commande qui le produit.
- **FR-007** : Les plans hors dépôt MUST être listés avec un statut vérifié et une cible SpecKit.
- **FR-008** : Aucune correction de cette spec ne MUST modifier le comportement du runtime.

### Key Entities

- **SpecStatus** : statut déclaré, date, preuve, reste ouvert.
- **EcartDocumentaire** : affirmation, fichier:ligne, réalité vérifiée, correctif appliqué.
- **EtatDesLieux** : document daté, chiffres mesurés, commandes de reproduction.
- **PlanHorsDepot** : chemin, statut d'exécution, cible SpecKit.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** : 100 % des specs présentes portent un statut conforme au code, vérifié une par une.
- **SC-002** : Zéro affirmation « branché » sans importateur, vérifiée par grep.
- **SC-003** : Zéro spec fantôme dans le tableau du programme.
- **SC-004** : Zéro dépendance citée dans le README et absente de `pyproject.toml`.
- **SC-005** : L'état des lieux est reproductible : chaque chiffre est obtenu par la commande citée, exécutée le jour du document.
- **SC-006** : `pytest`, `ruff`, `cargo test` restent verts ; aucune ligne de `src/` n'est modifiée.

## Assumptions

- Les écarts relevés sont documentaires : l'audit du 2026-12-01 n'a trouvé aucun écart de comportement produit.
- Les plans `.kilo/plans/` restent hors dépôt dans cette spec ; leur migration est enregistrée comme travail à planifier, pas exécutée ici.
- Le commit `f1197c3` sera poussé séparément : cette spec ne pousse rien.
