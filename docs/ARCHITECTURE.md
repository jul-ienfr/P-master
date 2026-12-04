# Architecture

Ce document décrit **ce qui existe**, pas ce qu'on aimerait faire. Chaque affirmation est vérifiable par une commande citée. L'état daté du projet est dans [`ETAT_DES_LIEUX.md`](ETAT_DES_LIEUX.md) ; la répartition Rust/Python ligne à ligne dans [`rust-migration-ledger.md`](rust-migration-ledger.md).

## 1. La règle qui ordonne tout

La constitution (`.specify/memory/constitution.md` §II) sépare deux natures de code :

| Nature | Langage | Ce qui en dépend |
|---|---|---|
| **Calcul chaud et déterministe** — ce qui produit une décision | Rust | La décision doit être reproductible : même entrée, même sortie, sur toute machine |
| **Perception, transport, orchestration** — ce qui alimente et applique | Python | Ce sont des E/S, des pilotes, du GPU et des intégrations : les porter en Rust n'apporterait pas de déterminisme |

Cette frontière n'est pas théorique : chaque calcul de cette nature a un **test de parité** qui compare le Rust à une référence Python figée, et un **repli Python** identique, lui-même vérifié.

## 2. Les trois binaires

```
┌─────────────────────────────────────────────────────────────┐
│  Python (src/)  — le runtime                                │
│  capture → OCR → état canonique → décision → action         │
└───────────────┬─────────────────────────────────────────────┘
                │  PyO3 (postflop_solver_py)      HTTP (Facultatif)
                ▼                                  ▼
┌──────────────────────────────┐      ┌───────────────────────┐
│  solveur Rust (src/*.rs)     │      │  gto_server (HTTP)    │
│  solveur, équité, EV, MES,   │      │  même crate, exposé   │
│  bankroll, porte d'action    │      │  sur 127.0.0.1:8765   │
└──────────────────────────────┘      └───────────────────────┘
```

Deux clients lisent le runtime, en plus des scripts : le site React
(`website/`, analyse hors session) et le cockpit natif (`cockpit/`, Rust +
egui, supervision en direct). Le cockpit est **en lecture seule** : il lit
`/runtime-snapshot` sur la boucle locale et n'envoie aucune commande.

Trois façons d'appeler le calcul, dans l'ordre de préférence :

1. **Binding natif** (PyO3, `python_bindings/`) — pas de processus, pas de HTTP. `SolverProvider` l'utilise par défaut quand l'extension est présente (`src/solver/provider.py`).
2. **`gto_server`** — même code Rust derrière HTTP, pour isoler le solveur dans son propre processus.
3. **Repli Python** — dans chaque module porté, si l'extension n'est pas construite. Identique au Rust par construction : c'est ce que vérifie la parité.

## 3. Le flux de décision, étage par étage

Les étages sont ceux que la boucle publie réellement (`src/runtime/loop.py`, `_set_loop_stage`) :

| Étage | Fichier | Rôle | Langage |
|---|---|---|---|
| `capture_frame` | `src/vision/capture.py` | Fenêtre → image (WGC, DXcam, BitBlt) | Python (API Windows) |
| `process_frame` | `src/runtime/frame_pipeline.py` | Détection YOLO, OCR, cartes | Python → GPU |
| `convert_state` | `src/bot/state_resolver.py` | Image → état canonique | Python |
| `build_snapshot` | `src/bot/live_execution.py` | État → contexte de décision | Python |
| `decision_gate_flow` | `src/bot/gate_flow.py` | Porter, décider, exécuter | Python → **Rust** |
| `publish_state` | `src/bot/operator_snapshot.py` | Publier l'état opérateur | Python |

Le cockpit natif consomme ce dernier bloc via `/runtime-snapshot` ; aucune logique de décision n'y est dupliquée — il affiche les codes de motif produits par `src/state_validation.rs`.

**Ce que fait le Rust dans la décision** : le solveur résout l'arbre ; `action_policy.rs` choisit entre GTO et exploitation ; `state_validation.rs` décide si l'action peut partir ; `range_update.rs` resserre la range villain avant le solve. Tout le reste de cet étage est de l'assemblage.

### Parallélisme

La boucle **ne bloque pas** sur la décision (`src/runtime/decision_pipeline.py`) : elle publie le snapshot stabilisé dans une file (taille 1, remplacement) et repart capturer la frame suivante. Un worker consomme la requête. Trois garde-fous :

- seul le spot courant est exécuté (`spot_key` le plus récent) ;
- une requête plus vieille que `max_decision_age_s` est écartée ;
- la porte re-vérifie le même spot au moment du clic.

`POKER_SERIAL_DECISION=1` réactive l'ancien chemin séquentiel, pour le débogage et l'A/B.

## 4. Les couches Python, et leurs vraies dépendances

Vérifié par `grep -rn "^from src\." src/<paquet>` :

```
contracts  ← personne            (feuille : n'importe aucun paquet interne)
solver     → runtime             (HealthMonitor uniquement)
data       → runtime             (résolution de pseudos)
vision     → bot, runtime        (types canoniques)
runtime    → bot, solver, vision (orchestration : c'est son rôle)
bot        → data, runtime, solver, vision
api        → contracts, data, runtime
```

Trois dépendances « à contre-sens » existent et sont assumées :

| Import | Pourquoi |
|---|---|
| `solver/provider.py` → `runtime/health.py` | Le fournisseur surveille la santé de son backend (local ou HTTP) |
| `data/database.py` → `runtime/player_name_resolver.py` | La base nomme les joueurs ; le résolveur en est la source unique |
| `bot/*` → `vision/models.py` | `TableState` et `DetectionResult` sont le contrat de sortie de la vision |

Ces trois points sont les seuls cycles potentiels. Les rompre demanderait de déplacer ces types dans `contracts/`, ce qui est un chantier (spec `006`, non écrite).

## 5. Les contrats entre les couches

| Contrat | Fichier | Ce qu'il garantit |
|---|---|---|
| `SpotSnapshot` / `SolveRequestV2` / `SolveResponseV2` | `src/contracts/v2_contracts.py` | Forme stable entre runtime, solveur et outils |
| `InputBackend` (v1) / `InputBackendV2` | `src/bot/input/contract.py` | L'injection souris/clavier est derrière une interface, indépendante de son palier |
| Protocole carte | `src/bot/input/protocol.py` ↔ `firmware/pico_hid/src/main.c` | Mêmes constantes, vérifié par `tests/test_firmware_protocol_sync.py` |
| Codes de motif de la porte | `src/state_validation.rs` → `sanity_checker.py` | Le Rust renvoie les codes, le Python les messages : aucune phrase dupliquée |
| Journal de décision | `src/runtime/decision_log.py` | Schéma versionné, `spot_id` corrélé, versions par décision |

## 6. Ce qui est en Rust, avec sa preuve

Chaque ligne est soutenue par un corpus figé et une falsification rejouée.

| Module Rust | Porté depuis | Corpus de parité |
|---|---|---|
| `solver.rs`, `action_tree.rs`, `bet_size.rs`, `gto_api.rs` | — (natif) | Tests Rust + gates CI |
| `multiway.rs` | — (natif) | Tests Rust + benchmark 3–6 |
| `equity.rs`, `ev.rs` | — (natif) | Tests Rust |
| `utility.rs` (MES) | — (natif) | Tests Rust |
| `bankroll.rs` | `session_manager.py` | 16 tests contre les tables de `probabilites.md` |
| `range_update.rs` | `range_updater.py` | 1 868 cas (`strategy_parity_corpus.json`) |
| `action_policy.rs` | `decision_maker.py` | 108 + 1 560 cas (même corpus) |
| `state_validation.rs` | `sanity_checker.py`, `poker_state_validator.py` | 1 193 cas (`state_parity_corpus.json`) |

Une migration s'y termine par : corpus généré depuis la **référence Python**, portage, parité sur le natif **et** le repli, falsification (mutant dans le Rust → échec nommé), restauration.

## 7. Ce qui reste en Python, et pourquoi

| Composant | Raison |
|---|---|
| Vision (capture, YOLO, OCR) | Dépendances natives GPU, interfaces Python |
| Assemblage d'état (`state_resolver`, `table_tracker`) | Machine à états avec lissage et E/S ; la **décision** est en Rust |
| Réconciliation de pot, quarantaine de stack | État mutable et horloge ; les porter demande de descendre cet état en Rust |
| Journal de décision | Schéma et lisibilité acquis sans portage |
| Cache de spots | Reproduire `json.dumps` octet pour octet : piège de parité pour ~20 µs |
| Injection souris/clavier | E/S, pilotes, transport vers un microcontrôleur |
| AIVAT/MIVAT, API HTTP, interface, scripts de recherche | Outillage hors boucle chaude ; l'équité qu'ils consomment est en Rust |

## 8. La carte, en bout de chaîne

`firmware/pico_hid/` présente la carte comme un **HID composite** (souris absolue, clavier 6KRO, interface vendor). L'hôte pilote trois paliers, sélectionnables par `humanization.input_backend` : `win32` (défaut), `sendinput`, `interception`, `hid`. Le transport vers la carte est un paramètre (série, HID brut, UDP), jamais un choix figé.

Le palier `hid` transporte des **macros** : la carte rejoue le geste à 1 kHz sur sa propre horloge, ce qui découple la cadence du geste de l'ordonnanceur du PC hôte. En topologie distante et multi-écran, l'hôte peut aussi fermer la boucle sur la position relue dans la capture (`src/bot/input/servoing.py`), sans connaître la position absolue.

Le firmware n'a jamais tourné sur une carte : il est vérifié par cohérence de protocole, pas en HIL.

## 9. Comment vérifier cette page

```bash
# Frontières entre paquets
grep -rn "^from src\." src/<paquet> --include=*.py

# Étages de la boucle
grep -n "_set_loop_stage" src/runtime/loop.py

# Parité des ports Rust
pytest tests/test_strategy_parity.py tests/test_state_parity.py -q

# Cohérence firmware
pytest tests/test_firmware_protocol_sync.py -q
```
