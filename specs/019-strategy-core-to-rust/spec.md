# Feature Specification: Porter en Rust les calculs stratégiques bornés

**Feature Branch**: `019-strategy-core-to-rust`

**Created**: 2026-12-01

**Status**: Livrée (2026-12-02) — `tasks.md` 20/20 cochées. Parité : 1 868 cas de range, 108 normalisations, 1 560 sélections, natif et repli. Falsification rejouée : coefficient `aggressive/weak` 0.25 → 0.26 → 12 échecs nommés sur le seul chemin natif ; restauration → vert.

**Input**: Registre de migration §« À porter en priorité » (lignes « Orchestrateur de politique », « Cache de spots ») et spec `015` (constat que `007-rust-core-migration` n'a jamais eu de dossier). Demande de l'opérateur : « un plan SpecKit, puis l'appliquer à 100 % ».

## Contexte

La constitution §II impose le Rust pour le cœur chaud et déterministe, et §IX exige une seule implémentation de production par fonction. Le registre liste six composants « à porter » ; deux d'entre eux sont des **calculs purs, bornés et sans dépendance Python** : la mise à jour bayésienne des ranges villaun et la sélection d'action. Ce sont les seuls portables **avec une parité vérifiable octet pour octet**, et donc les seuls qu'on peut livrer sans risque de régression silencieuse.

Trois composants ne sont **pas** dans cette spec, et c'est un choix motivé :

- **État canonique et validateurs** (`state_resolver.py`, `poker_state_validator.py`, `sanity_checker.py`, `table_tracker.py` — 2 258 lignes) : la logique est entremêlée à la machine à états et aux E/S du tracker ; la porter exige une refonte préalable, pas un déplacement. Aucun test de parité ne peut être écrit avant que les frontières existent.
- **Post-traitement vision** : dépend d'OpenCV, de l'OCR et de YOLO ; c'est de l'adaptation de données, pas du calcul.
- **Clé de cache de spots** : la clé actuelle est un SHA-256 d'un JSON trié produit par Python. La reproduire en Rust impose de répliquer exactement `json.dumps(sort_keys=True, default=str)` et les arrondis flottants — un piège de parité sans gain mesurable (l'opération coûte ~20 µs). Elle reste en Python, et le registre le dit.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Le resserrement des ranges ne dépend plus de Python (Priority: P1)

En tant que mainteneur, je veux que la mise à jour bayésienne des ranges villain soit calculée en Rust, afin que le résultat soit identique à l'octet près et ne puisse plus diverger entre le runtime et les outils de recherche.

**Why this priority**: c'est un calcul pur, appelé à chaque solve, avec des poids codés à la main — exactement la classe de défaut que §IX veut éliminer.

**Independent Test**: un corpus de cas (range de base × historique d'actions × rue × texture) exécuté par le Python et par le Rust doit produire des chaînes **identiques**.

**Acceptance Scenarios**:

1. **Given** une range de base et un historique d'actions, **When** le Rust et le Python calculent la range resserrée, **Then** les deux chaînes sont identiques caractère pour caractère.
2. **Given** une range qui deviendrait vide, **When** le resserrement s'applique, **Then** le repli « combos forts restants » produit la même chaîne dans les deux langages.
3. **Given** une texture de board en majuscules ou minuscules, **When** le resserrement s'applique, **Then** les deux langages traitent la valeur de la même façon.

---

### User Story 2 - La sélection d'action est calculée une seule fois (Priority: P1)

En tant que mainteneur, je veux que la normalisation d'action du solveur et la sélection GTO/exploit/RL soient calculées en Rust, afin qu'il n'existe qu'une implémentation testable de la décision finale.

**Why this priority**: c'est le point où une réponse solveur devient une action réelle ; deux implémentations y seraient un risque direct.

**Independent Test**: un corpus d'actions solveur (dont `allin_*`, `bet_X`, `raise_X`, actions illégales) et de profils villain produit la même action choisie et la même source (`GTO_RUST`, `EXPLOIT_EV`, `RL_VALIDATED`) dans les deux langages.

**Acceptance Scenarios**:

1. **Given** une action solveur `allin_50` et des actions légales contenant `ALL_IN`, **When** la normalisation s'applique, **Then** le résultat est `ALL_IN`, jamais `FOLD`.
2. **Given** un gain EV inférieur au seuil de déviation, **When** la sélection s'applique, **Then** l'action GTO est conservée.
3. **Given** un profil sous le seuil de déviation (`deviation_cap < 0.08`), **When** la sélection s'applique, **Then** la source est `GTO_RUST`.

---

### User Story 3 - Les outils de recherche utilisent le même calcul (Priority: P2)

En tant que chercheur, je veux que `research/` appelle le même code Rust que le runtime, afin qu'une mesure hors ligne ne mesure pas une autre fonction.

**Independent Test**: le wrapper Python n'a plus qu'une seule implémentation active ; le test de parité compare Rust à une **fixture figée**, pas à une seconde implémentation Python.

### Edge Cases

- Range de base vide ou malformée : les deux langages doivent retourner une chaîne vide, jamais lever.
- Item de range avec suffixe `+` : le `+` est retiré à l'analyse mais le texte de sortie conserve l'ordre d'origine.
- Action inconnue (`FOLD`, `SIT_OUT`) : aucune mise à jour de poids.
- `street` négatif ou `None` : aucun resserrement par rue.
- `min_weight` supérieur à 1 : le repli s'applique, jamais une range vide.

## Requirements *(mandatory)*

- **FR-001** : Le resserrement des ranges MUST être calculé en Rust (`range_update.rs`), exposé par PyO3.
- **FR-002** : La normalisation d'action et la sélection GTO/exploit/RL MUST être calculées en Rust (`action_policy.rs`), exposées par PyO3.
- **FR-003** : Le wrapper Python MUST déléguer au natif quand il est disponible, et MUST conserver un repli Python **identique** quand il ne l'est pas.
- **FR-004** : Un test de parité MUST comparer les deux implémentations sur un corpus partagé, et échouer sur toute différence de chaîne.
- **FR-005** : Le corpus de parité MUST être un fichier de fixture versionné, pas une liste écrite dans le test.
- **FR-006** : `docs/rust-migration-ledger.md` MUST être mis à jour dans le même changement.
- **FR-007** : Aucun comportement observable du runtime ne MUST changer (mêmes décisions sur les rejeux existants).

## Success Criteria *(mandatory)*

- **SC-001** : 100 % du corpus de parité identique entre Rust et Python (0 divergence).
- **SC-002** : La suite Python complète reste verte, sans modification des tests existants.
- **SC-003** : `cargo test`, `cargo clippy -D warnings`, `cargo fmt --check` verts.
- **SC-004** : Le test de parité échoue si l'on modifie un coefficient de poids d'un seul côté (falsification vérifiée).
- **SC-005** : La CI reste verte sur le commit poussé.

## Assumptions

- L'extension native reste construite par `uv sync` (maturin) : ajouter une fonction PyO3 dans le crate existant ne change pas le pipeline de build.
- Le corpus de parité est généré une seule fois depuis le Python actuel, puis figé : c'est une photo du comportement, pas une seconde implémentation.
- L'état canonique et la vision restent en Python : cette spec ne les couvre pas, et le registre le dira explicitement.
