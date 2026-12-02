# Feature Specification: Porter les validateurs d'état et la porte d'action en Rust

**Feature Branch**: `020-state-validators-to-rust`

**Created**: 2026-12-02

**Status**: Livrée (2026-12-02) — `tasks.md` 19/19 cochées. Parité : 57 cas de porte, 10 de validateur, 528 de règles. Falsification rejouée : seuil 0,45 → 0,46 → 2 échecs nommés ; restauration → vert.

**Input**: Registre de migration, ligne « État canonique et validateurs » (P1), et spec `019` qui a laissé ce composant ouvert en indiquant qu'il fallait d'abord isoler des fonctions pures.

## Contexte

Après la spec `019`, le registre pointe une spec `020` pour l'état canonique. La lecture du code affine la cible : l'assemblage (`state_resolver.py`) et la machine à états (`table_tracker.py`) mêlent calcul, historique de lissage et E/S — ils ne sont pas portables en l'état. En revanche, **la décision de sûreté** l'est entièrement :

- `PokerStateValidator.validate` (79 l.) est une fonction pure des champs de l'état ;
- `SanityChecker.evaluate_action_gate` (194 l.) décide d'autoriser ou non une action à partir de l'intention, de l'état du tracker et des coordonnées — sans horloge ni E/S. C'est la barrière fail-closed du projet ;
- sept règles annexes du `SanityChecker` sont pures : nouvelle main sur chute du pot, réinitialisation du board, transition de board dans la même main, confirmation multi-frame, chute de stack suspecte, filtrage des cartes fantômes, coordonnées requises par action.

Ce sont exactement les calculs où une divergence silencieuse coûte le plus cher : une porte qui laisse passer une action qu'elle devait bloquer, ou l'inverse. Ils passent en Rust avec parité vérifiée.

**Reste en Python, avec la raison écrite** : `validate_pot_evolution` et `validate_stack_read` portent un état mutable de réconciliation et de quarantaine (`_pot_discrepancy_count`, `_stack_ocr_quarantine_until`, horloge) ; les porter exigerait de déplacer cet état, ce qui est un autre chantier. `state_resolver` et `table_tracker` restent des couches d'assemblage et de machine à états.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - La porte d'action décide en Rust (Priority: P1)

En tant qu'opérateur, je veux que l'autorisation d'une action live soit calculée par une seule implémentation déterministe, afin qu'aucune version du code ne puisse diverger sur une décision de sûreté.

**Independent Test**: un corpus d'intentions, d'états et de coordonnées produit la même liste de motifs, le même statut et le même verdict dans les deux langages.

**Acceptance Scenarios**:

1. **Given** une confiance d'état sous 0,45, **When** la porte évalue, **Then** le motif `LOW_STATE_CONFIDENCE` est présent et le statut n'est pas `allowed`.
2. **Given** une action `BET` sans montant, **When** la porte évalue, **Then** `BET_SIZE_MISSING` est présent.
3. **Given** des coordonnées d'exécution incomplètes pour l'action, **When** la porte évalue, **Then** `MISSING_COORDINATES` est présent et le statut est `blocked`.
4. **Given** un état cohérent et complet, **When** la porte évalue, **Then** `allowed` est vrai et la liste de motifs est vide.

---

### User Story 2 - La validation d'état est calculée une seule fois (Priority: P1)

En tant que mainteneur, je veux que la classification `fully_valid` / `degraded_valid` / `soft_invalid` / `hard_invalid` vienne du Rust, afin que l'état publié ne dépende pas d'une seconde implémentation.

**Acceptance Scenarios**:

1. **Given** un board de 3 cartes et une street `PREFLOP`, **When** la validation s'applique, **Then** le motif `street_board_mismatch` est présent et l'état est `hard_invalid`.
2. **Given** une confiance sous 0,6 sans autre motif, **When** la validation s'applique, **Then** l'état est `degraded_valid`.

---

### User Story 3 - Les règles de cohérence du tracker sont partagées (Priority: P2)

En tant que mainteneur, je veux que les sept règles pures du `SanityChecker` vivent en Rust, afin que le runtime et les outils de rejeu appliquent la même règle.

### Edge Cases

- Pot non numérique : la coercition Python (`float` échoue → `-1.0`) reste dans le wrapper, le Rust reçoit l'absence de valeur et la traite comme invalide.
- `board` vide et pot nul : pas de `MISSING_POSTFLOP_POT` (le motif n'existe qu'avec un board).
- Plus de 5 cartes de board : `board_count_invalid` côté validateur, `BOARD_UNCERTAIN` côté porte.
- Stage inconnu dans `validate_board_cards` : la liste est rendue telle quelle, sans filtrage.
- `action` en minuscules : la comparaison de légalité porte sur la forme majuscule.

## Requirements *(mandatory)*

- **FR-001** : La porte d'action MUST être calculée en Rust (`evaluate_action_gate` dans `src/state_validation.rs`) ; le Python ne fait que les effets de bord (journal, callback).
- **FR-002** : `PokerStateValidator.validate` MUST être calculé en Rust.
- **FR-003** : Les sept règles pures du `SanityChecker` MUST être calculées en Rust.
- **FR-004** : Le wrapper Python MUST déléguer au natif et MUST conserver un repli identique.
- **FR-005** : Un corpus figé MUST couvrir la porte, le validateur et les sept règles ; la parité MUST être testée sur le natif **et** sur le repli.
- **FR-006** : Les messages et contextes des motifs MUST rester identiques à l'octet près (le Rust renvoie les codes, le Python les formate).
- **FR-007** : Aucun test existant ne MUST être modifié.
- **FR-008** : `docs/rust-migration-ledger.md` MUST distinguer ce qui est porté de ce qui reste, avec la raison.

## Success Criteria *(mandatory)*

- **SC-001** : 100 % du corpus identique entre Rust et Python (0 divergence).
- **SC-002** : `pytest` complet vert, sans modification des tests existants.
- **SC-003** : `cargo test`, `cargo clippy -D warnings`, `cargo fmt --check` verts (crate racine et bindings).
- **SC-004** : La falsification échoue : modifier un seuil dans le Rust fait échouer le test de parité en nommant le cas.
- **SC-005** : CI verte sur le commit poussé.

## Assumptions

- Le Rust renvoie des **codes de motif** stables, pas des phrases : les messages restent côté Python, donc la présentation n'est pas dupliquée.
- `max_pot_allowed` reste un paramètre (défaut 200 000), pour ne pas figer une constante d'exploitation dans le calcul.
