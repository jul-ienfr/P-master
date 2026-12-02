# Refonte du moteur probabiliste — Poker-master V2

**Statut : Exécuté** (vérifié le 2026-12-01).
> Synthèse P0–P5 : `docs/AUDIT_P0-P5_SYNTHESIS.md`. Voir `docs/PLANS_REGISTRY.md`.

---


## Contexte (audit)

Le noyau est un solveur **DCFR** complet et solide (`src/solver.rs:11-105`, node-locking natif `solver.rs:257-259`, compression regrets, isomorphisme de couleurs), mais il est **contourné en partie réelle** :

| # | Problème | Preuve |
|---|---|---|
| P1 | Solver injoignable dès qu'il y a ≥1 action d'historique → fallback biaisé FOLD sur la plupart des spots postflop | `v2_api.rs:884` refuse l'historique ; le runtime l'envoie toujours (`decision_maker.py:477`) |
| P2 | `allin_*` normalisé en FOLD ; tailles ≠ BET_50/BET_75 → `BET_SIZE_MISSING` bloqué | `decision_maker.py:1144-1167`, `sanity_checker.py:328-338` |
| P3 | Action choisie = fréquence moyenne max sur la range, pas EV du combo héro ; tous les EV alternatifs identiques ; pas d'échantillonnage mixte | `gto_api.rs:211-243` |
| P4 | Préflop = charts codés en dur toutes positions ("TT+, AQs+, AKo") ; aucune équité/pot-odds en Python ; pas de blockers ; ranges villains statiques sans resserrement par street | `preflop_ranges.py:31,43`, `decision_maker.py:1169-1204` |
| P5 | Multiway non supporté (HU only) mais joué quand même avec un seul villain range | `v2_api.rs:382,867-869`, `table_tracker.py:812-843` |
| P6 | Rake modélisé en déflatant le pot au lieu du paramètre arbre | `decision_maker.py:443-444`, `gto_api.rs:308` |
| P7 | Exploitation par biais scalaires (call/fold/pressure bias) ignorante des EV ; ICM dead code ; validation offline circulaire (10 records synthétiques, pas de best-response réel) | `decision_maker.py:687-729`, `icm_calculator.py:102-127`, `research/self_play.py:104-114` |

## Décisions actées

1. Périmètre : **P0 fiabilisation + refonte stratégie complète**.
2. Multiway : **solver multiway réel** dans le moteur Rust.
3. Préflop : **double mode configurable** — pré-calculé (défaut) ou résolution live.

## Plan par phases

### Phase 0 — Fiabiliser l'existant (P0)

1. **Brancher l'historique au solveur** : au lieu de reconstruire depuis le préflop, démarrer l'arbre à l'état courant (board, pot, stacks, street courants déduits du tracker). Supprimer/refondre le garde `action_history_not_supported` de `can_bridge_to_legacy` (`v2_api.rs:882-886`). Les actions déjà jouées deviennent le point d'entrée, pas une erreur.
   - Fichiers : `src/v2_api.rs`, `src/gto_api.rs`, `src/bot/decision_maker.py:430-485`.
2. **Corriger la traduction d'actions** : mapper `allin_*` → `ALL_IN` (jamais FOLD) ; parser toute taille `bet_X`/`raise_X`/`allin_X` en montant exécutable (fraction de pot × pot courant, arrondi BB) au lieu de ne reconnaître que `BET_50/BET_75`.
   - Fichiers : `src/bot/decision_maker.py:274-313,1144-1167`, `src/bot/sanity_checker.py:328-338`.
3. **Sélection par EV du combo exact** : côté Rust, retourner pour chaque action l'EV du combo héro précis (déjà présent dans la matrice de stratégie) plutôt que la fréquence moyenne range ; ajouter option `sample_mixed=true` qui échantillonne selon les fréquences du combo (random seed loggé). Les `ev_by_action` deviennent alors significatifs.
   - Fichiers : `src/gto_api.rs:211-243`, `src/bot/decision_maker.py:1005-1040`.
4. **Rake dans l'arbre** : propager `rake_rate`/`rake_cap` via `SolveRequestV2` et supprimer le hack pot×0.95.
   - Fichiers : `src/v2_api.rs`, `src/gto_api.rs:304-318`, `decision_maker.py:407-408,443-444`.

**Validation P0** : pytest unitaires sur `_normalize_solver_action` (allin jamais→FOLD), test d'intégration solve avec historique non vide, comparaison avant/après sur corpus replay (`research/run_validation_suite.py`).

### Phase 1 — Préflop dual-mode

5. Ajouter `preflop.mode = "precomputed" | "live"` dans `config.json` (+ env `POKER_PREFLOP_MODE`), défaut `precomputed`. Résolution via `src/config.py` / `session.py` comme les flags RL existants.
6. **Générateur hors-ligne** (`scripts/gen_preflop_solutions.py`) : résoudre les spots canoniques (RFI, vs raise, vs 3bet × position × profondeur 20-100bb) avec le moteur DCFR existant, stocker stratégies+EV compressées sur disque (npz/parquet sous `models/preflop/`).
7. **Loader runtime** : remplace le fast-path chart (`preflop_support.run_preflop_fast_path`) par lecture cache <10ms ; fallback charts si solution manquante.
8. **Mode live** : même chemin que postflop (arbre preflop complet via `ActionTree`), réservé aux machines puissantes, avec time budget strict.

### Phase 2 — Ranges dynamiques + exploitation EV-based

9. **Resserrement bayésien par street** : après chaque action villain observée (call/bet/raise), repondérer la range villain (les mains incompatibles avec l'action perdent du poids) avant chaque solve. Utiliser le node-locking natif du solver pour injecter cette range mise à jour.
   - Fichiers : nouveau module `src/bot/range_updater.py`, branché dans `decision_maker.get_best_action`.
10. **Exploitation par EV-delta** : remplacer les biais scalaires de `_select_exploit_action` par : calculer la stratégie maximalement exploitative contre la range lockée (le solver calcule déjà la MES pour l'exploitabilité, `src/utility.rs:280-324`), dévier seulement si gain EV > seuil × confiance profil (cap `deviation_cap` conservé).
11. Activer le chemin ICM : peupler `tournament_data` depuis la session/table tracker (dead code aujourd'hui).

### Phase 3 — Solver multiway réel

12. Étendre le moteur Rust à N joueurs : généraliser la boucle `for player in 0..2` (`solver.rs:74,122`), les ranges `[Range; 2]` (`src/card.rs` CardConfig), les cfreach par joueur, et `compute_exploitability`/MES à N joueurs. Cible : HU puis 3-way (priorité), 4+ way ensuite.
13. Exposer `villain_ranges[]` multiple dans `SolveRequestV2`/`gto_server` ; le runtime envoie une range par villain actif (`decision_maker.py:469`).
14. Garde-fous mémoire/temps : cap nombre de mains total, itérations réduites automatiquement en multiway, fallback HU-vs-villain-principal si budget dépassé.

### Phase 4 — Abstraction de mises élargie

15. Paramétriser `BetSizeOptions` (actuellement figé `"50%,100%"` / `"2.5x"`, `gto_api.rs:295`) via `SolveRequestV2` : bets `33%/50%/75%/100%`, raises `2.5x/3x`, donks activables. Presets par profondeur/street dans `tree_presets`.

### Phase 5 — Évaluation scientifique + gate

16. **Simulateur Monte-Carlo** : piloter pokerkit/pypokerengine (déjà sondés dans `research/challengers.py`) pour faire jouer les politiques entre elles sur ≥10k mains × pool d'opposants divers (nit/TAG/LAG/station/whale synthétiques). Winrate bb/100 ± IC95.
17. **Best-response réel** : métrique d'exploitabilité d'une politique sur un corpus via MES du solver (réutiliser `utility.rs:280-324`), remplaçant le pseudo-LBR circulaire de `self_play.py:140-164`.
18. Brancher ces artifacts dans le go-live gate (`src/runtime/go_live_gate.py`) : seuil min winrate/exploitabilité en plus des métriques opérationnelles.

## Risques & mitigations

- **Perf multiway** : explosion mémoire (mains^N). Mitigé par caps + fallback HU (phase 3, étape 14).
- **Régression clics live** : chaque phase validée en shadow mode (`archive/doc/SHADOW_MODE_PROCEDURE.md`) avant activation ; gates sanity inchangées.
- **Timebank** : budgets temps stricts conservés (1s solve), cache disque preflop pour le mode défaut.
- **Compat Python 3.11 / wheelhouse** : recompiler `postflop_solver_py` (maturin) après chaque changement Rust.

## Ordre d'exécution recommandé

Phase 0 → validation → Phase 5 (étapes 16-17 d'abord, pour mesurer objectivement les gains des phases suivantes) → Phase 1 → Phase 2 → Phase 4 → Phase 3 (la plus lourde).

## Hors scope

- Refonte vision/OCR, table selection (bumhunter), UI/website.
