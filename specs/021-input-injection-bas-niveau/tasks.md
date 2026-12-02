# Tasks: Injection d'entrées au niveau matériel

**Input**: `specs/021-input-injection-bas-niveau/spec.md`, `plan.md`

## Phase 0: Décisions et mesures

- [x] T001 ~~Trancher D1~~ **Fait 2026-12-02 : les trois topologies restent possibles** — transport configurable, jamais figé.
- [x] T002 ~~Trancher D2~~ **Fait 2026-12-02 : RP2040 + TinyUSB**, en variante Pico W pour le réseau.
- [x] T003 ~~Trancher D3~~ **Fait 2026-12-02 : Interception inclus**, transitoire.
- [ ] T004 Trancher D4 (conformité) : cadrer comme fidélité d'entrée, ou amender la constitution §VII par une décision écrite et datée. Non bloquant pour les Phases 1–2.
- [ ] T005 Écrire `scripts/measure_input_baseline.py` : nombre d'appels système par clic, cadence réelle des pas, écart au `dt` prévu, latence down→up.
- [ ] T006 Figer `evidence/input_baseline_<date>.json` : base chiffrée de comparaison.

## Phase 1: Contrat v2 et refactor neutre (aucun changement de comportement)

- [x] T007 Créer `src/bot/input/contract.py` : `InputBackend` v1 conservé + `InputBackendV2` (`move_abs`, `move_rel`, `button`, `key`, `flush`, `health`, `close`), `BackendHealth`, `validate_backend_name`. *Fait — `HidFrame`/`HidMacro`/`Keymap` reportés en Phase 3-4 avec le protocole.*
- [x] T008 Déplacer `Win32Backend` vers `src/bot/input/backends/win32.py` ; `action_controller.py` importe le contrat, plus d'appels Win32 directs.
- [x] T009 Créer `src/bot/input/__init__.py` + `factory.py` : sélection depuis la config, erreur explicite si le palier est indisponible.
- [x] T010 Créer `RecorderBackend` (enregistre, sérialise, rejoue) pour les tests et le rejeu.
- [ ] T011 Router le clic time-bank (`src/runtime/loop.py`) par le contrat. *Déjà couvert : il passe par `action_controller.click_at`, qui utilise le backend injecté.*
- [x] T012 `pytest` : 6 398 tests verts **avant** la Phase 2 (preuve de refactor neutre).

## Phase 2: Palier SendInput

- [x] T013 `src/bot/input/backends/sendinput.py` : `SendInput` en lot, scan codes, absolu virtual-desktop, touches étendues, Unicode.
- [x] T014 Tests (`tests/test_input_sendinput.py`) : lot atomique, projection absolue (y compris origine négative), scan codes, extended, Unicode, `close()` qui relâche, `SendInput` partiel qui lève.
- [x] T015 `config.example.json` : `input_backend` documenté avec `sendinput` ; défaut inchangé (`win32`).
- [ ] T016 Benchmark : comparer le palier 2 au palier 1 sur la base de T006. *Nécessite T005/T006 (mesure de base) et une session live.*

## Phase 3: Firmware et protocole

- [x] T017 Spécifier le protocole v1 : trame, CRC16, types, MACRO, ACK/NACK, séquence. *Fait — `src/bot/input/protocol.py` fait foi, doc à recopier en T044.*
- [x] T018 `tools/hid_sim.py` : simulateur de firmware (mêmes trames, horloge virtuelle) utilisable sans matériel.
- [x] T019 `tests/test_input_protocol.py` : CRC invalide, trame tronquée, retry, dédup de séquence, `RESET`, COBS, keymap.
- [ ] T020 `firmware/pico_hid/` : descripteur HID (souris absolue + clavier 6KRO + collection vendor), énumération unique. **Matériel requis.**
- [ ] T021 Firmware : boucle 1 kHz, tampon circulaire 256 trames, watchdog 500 ms, `RESET`, arrêt d'urgence GPIO. **Matériel requis** ; le simulateur en est la référence de comportement.
- [ ] T022 Firmware : négociation `HELLO` (version, capacités), `STATS` (cadence, CRC, uptime). **Matériel requis.**
- [ ] T023 Firmware : transports USB (CDC + HID brut) **et** réseau UDP (Wi-Fi CYW43, variante W5500), sélection sans reflash (FR-013). **Matériel requis.**
- [x] T024 Test de firmware sur simulateur : macro de 60 pas rejouée à ±2 ms, position finale exacte.
- [ ] T025 Test : une seule carte, trois topologies — changer le transport sans reprogrammer. *Hôte fait (`discover` multi-canaux) ; vérification carte à faire en HIL.*

## Phase 4: Backend HID hôte

- [x] T026 `src/bot/input/transport.py` : série (COBS), HID brut (rapports 64 octets), UDP, découverte sur les trois canaux.
- [x] T027 `src/bot/input/backends/hid.py` : `move_abs`, `move_rel`, `button`, `key`, `type_text`, `flush`, `health`, `close`.
- [x] T028 `src/bot/input/keymap.py` + `config/keymaps/{azerty,qwerty}.json` : caractère → (usage, modificateurs), refus explicite si absent.
- [x] T029 Sélection de backend : `input_backend="hid"` construit le backend ; refus sans canal configuré, jamais de découverte implicite.
- [x] T030 Tests (`tests/test_input_hid.py`) : keymap AZERTY (chiffres, séparateur décimal), refus d'un caractère non mappé, `type_text` complet.
- [x] T031 Métriques : latence p50/p95/p99, NACK, état du périphérique via `health()`.

## Phase 5: Calibration et asservissement

- [x] T032 `src/bot/input/calibration.py` : projection écran ↔ plage HID (absolue et affine), invalidation sur changement de géométrie.
- [x] T033 Calibration par ancres : moindres carrés, persistance JSON avec date et géométrie.
- [ ] T034 Mode relatif + asservissement visuel (signal observable) en multi-écran et topologie distante. **Nécessite la capture live.**
- [x] T035 Test : après changement de résolution simulé, l'action est refusée jusqu'à recalibration (`StaleCalibrationError`).

## Phase 6: Palier Interception (transitoire)

- [ ] T036 `src/bot/input/backends/interception.py` (ctypes) + script d'installation/désinstallation du pilote.
- [ ] T037 Contrôle de santé au boot : pilote absent → erreur explicite avec procédure.
- [ ] T038 Test : pass-through des entrées physiques non supprimé ; clic injecté non marqué comme injecté aux hooks bas niveau.

## Phase 7: Validation et durcissement

- [ ] T039 Fault injection : coupure du lien, NACK 10 %, arrêt d'urgence → aucune touche restée enfoncée, position finale correcte.
- [ ] T040 `tests/test_input_hil.py` (marqueur `hil`) : clic sur cible connue, frappe dans un éditeur, 1 000 clics à ±2 px.
- [ ] T041 Benchmark de latence et de cadence publié dans `evidence/`.
- [ ] T042 Falsification : watchdog désactivé → un test doit échouer en nommant le cas ; restaurer.
- [ ] T043 `pytest -m "not hil"` complet vert, sans modification des tests existants ; `ruff` vert.

## Phase 8: Documentation, configuration, exploitation

- [ ] T044 Réécrire `docs/hid_bridge.md` (paliers, protocole, firmware, e-stop, passthrough) et le marquer « implémenté » uniquement quand il l'est.
- [ ] T045 Écrire `docs/input-injection.md` : installation, calibration, arrêt d'urgence, diagnostic, retour arrière vers `win32`.
- [ ] T046 `config.example.json` : `bot.input.*` (transport, port/IP, keymap, calibration) ; synchroniser `config.json`.
- [ ] T047 Mettre à jour `docs/PLANS_REGISTRY.md` et `docs/rust-migration-ledger.md` si le codec passe en Rust.
- [ ] T048 Commit et push ; CI verte (suite `hil` exclue par défaut).

## Critère de fin

- [ ] D1–D3 tranchées (fait) ; D4 tranchée ou explicitement ajournée avec décision écrite.
- [ ] SC-001 à SC-005 mesurés, preuves dans `evidence/`.
- [ ] Un seul chemin d'injection actif par configuration, fail-closed, sans fallback.
- [ ] `pytest -m "not hil"` vert sans matériel ; `hil` vert avec matériel.
- [ ] Docs et `config.example.json` décrivent l'état réel.
- [ ] CI verte sur le commit poussé.
