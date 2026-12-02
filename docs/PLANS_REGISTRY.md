# Registre des plans — 2026-12-01

**Mise à jour du 2026-12-01 (spec `018`)** : les six plans sont désormais **versionnés** dans [`docs/plans/`](plans/README.md), statut daté en tête et contenu d'origine préservé — la constitution §IX est satisfaite. Le dossier de travail `.kilo/plans/` reste ignoré par git et n'est plus la référence. Ce registre garde la vue d'ensemble avec le statut d'exécution **vérifié sur le code** le 2026-12-01, pour qu'aucun plan ne soit ni cru exécuté ni oublié.

| Plan | Statut vérifié | Preuve | Suite |
|---|---|---|---|
| `1787680949274-refacto-tests-campagne` | **Exécuté** | Objectif : `src/main.py` 3 917 l. → < 800, `detector.py` 2 626 l., `server.py` 1 932 l. ; mesuré : `src/main.py` **836 l.**, `src/vision/detector.py` **549 l.**, `src/api/server.py` **354 l.** ; ruff complet en gate CI (`python-tests.yml:46`) ; couverture 58 % (cible 50 %) | Objectif « < 800 l. » de `main.py` raté de 36 lignes — reste mineur, non bloquant |
| `1787729447861-humanisation-execution` | **Exécuté** | `src/bot/humanization.py` + `tests/test_humanization.py` ; crochet HID = config + documentation seulement, `docs/hid_bridge.md` présent ; aucune clé `hid` dans `config.json` (conforme à la décision « option prête à brancher ») | — |
| `1787729676840-refonte-moteur-probabiliste` | **Exécuté** | Synthèse `docs/AUDIT_P0-P5_SYNTHESIS.md` : P0–P5 documentés, écarts = choix d'architecture assumés | — |
| `1787732851974-audit-vision-fiabilisation-multitable` | **Partiel** | Multi-table livré (`src/runtime/multi_table_loop.py`, câblé `src/main.py:356`) ; fiabilisation vision reprise par les specs `005` et `010` | Le reliquat vision non couvert par `005`/`010` n'est pas isolé dans une spec |
| `1787955589521-audit-complet-solver-vision-web` | **Partiel** | Suivi interne daté 2026-09-03 (« ✅ pytest 1068 passed », `cargo test --workspace` vert) ; **antérieur** aux specs `001`–`014` ; ses constats ouverts (boucle solve-jusqu'à-convergence, équité multiway exhaustive) ne sont pas tous repris | À recaler contre l'état 2026-12-01 ou à clore |
| `1788252732821-repo-hygiene-cleanup` | **Non exécuté** | `doc/` intact (19 fichiers), pas de `docs/assets/`, pas de `archive/doc/`, `.gitignore` sans `/logs/`, `/tmp_repro_test/`, `/runs/`, `models/` entier | Candidat à une spec `019-repo-hygiene` |

## Specs en cours (hors plans historiques)

| Spec | Statut | Preuve | Reste |
|---|---|---|---|
| `021-input-injection-bas-niveau` | **Partiel** (2026-12-02) | `src/bot/input/` (contrat, backends win32/sendinput/interception/hid, protocole, transport, calibration, keymap), `tools/hid_sim.py`, 81 tests d'entrée verts, `evidence/input_baseline_2026-12-02.json` | Firmware C RP2040 (T020–T023), HIL matériel (SC-001/SC-003), asservissement visuel multi-écran (T034), D4 conformité |

## Recommandation

Deux actions, hors périmètre de la spec `015` :

1. **Migrer les six plans dans le dépôt** (par exemple `docs/plans/`), en gardant leur contenu et en marquant leur statut — c'est une exigence §IX, pas une commodité.
2. **Écrire `019-repo-hygiene`** à partir du plan `1788252732821`, seul plan non exécuté et dont le contenu est encore entièrement valable.
