# Tasks: Injection d'entrées au niveau matériel

**Input**: `specs/021-input-injection-bas-niveau/spec.md`, `plan.md`

## Phase 0: Décisions et mesures

- [x] T001 ~~Trancher D1~~ **Fait 2026-12-02 : les trois topologies restent possibles** — transport configurable, jamais figé.
- [x] T002 ~~Trancher D2~~ **Fait 2026-12-02 : RP2040 + TinyUSB**, en variante Pico W pour le réseau.
- [x] T003 ~~Trancher D3~~ **Fait 2026-12-02 : Interception inclus**, transitoire.
- [ ] T004 Trancher D4 (conformité) : cadrer comme fidélité d'entrée, ou amender la constitution §VII par une décision écrite et datée. Non bloquant pour les Phases 1–2.
- [x] T005 Écrire `scripts/measure_input_baseline.py` : nombre d'appels système par clic, cadence réelle des pas, écart au `dt` prévu, latence down→up. → `scripts/measure_input_baseline.py` (suivi par git), modes `--dry-run` et `--json`.
- [x] T006 Figer `evidence/input_baseline_<date>.json` : base chiffrée de comparaison. → `evidence/input_baseline_2026-12-02.json` : win32 60 appels/courbe (1311,6 ms médiane), sendinput 1 appel (0,0 ms), hid simulé 1 appel (0,009 ms) — la mesure hid porte sur l'horloge virtuelle du simulateur et le dit.

## Phase 1: Contrat v2 et refactor neutre (aucun changement de comportement)

- [x] T007 Créer `src/bot/input/contract.py` : `InputBackend` v1 conservé + `InputBackendV2` (`move_abs`, `move_rel`, `button`, `key`, `flush`, `health`, `close`), `BackendHealth`, `validate_backend_name`. *Fait — `HidFrame`/`HidMacro`/`Keymap` reportés en Phase 3-4 avec le protocole.*
- [x] T008 Déplacer `Win32Backend` vers `src/bot/input/backends/win32.py` ; `action_controller.py` importe le contrat, plus d'appels Win32 directs.
- [x] T009 Créer `src/bot/input/__init__.py` + `factory.py` : sélection depuis la config, erreur explicite si le palier est indisponible.
- [x] T010 Créer `RecorderBackend` (enregistre, sérialise, rejoue) pour les tests et le rejeu.
- [x] T011 Router le clic time-bank (`src/runtime/loop.py`) par le contrat. → `loop.py:406` appelle `action_controller.click_at`, qui passe par `click_strategy` → `_foreground_click_at` → `self._backend()` : le backend injecté est bien traversé.
- [x] T012 `pytest` : 6 398 tests verts **avant** la Phase 2 (preuve de refactor neutre).

## Phase 2: Palier SendInput

- [x] T013 `src/bot/input/backends/sendinput.py` : `SendInput` en lot, scan codes, absolu virtual-desktop, touches étendues, Unicode.
- [x] T014 Tests (`tests/test_input_sendinput.py`) : lot atomique, projection absolue (y compris origine négative), scan codes, extended, Unicode, `close()` qui relâche, `SendInput` partiel qui lève.
- [x] T015 `config.example.json` : `input_backend` documenté avec `sendinput` ; défaut inchangé (`win32`).
- [x] T016 Benchmark : comparer le palier 2 au palier 1 sur la base de T006. → mode `--compare` de `scripts/measure_input_baseline.py` : écarts calculés sur la **même** exécution, jamais sur la base figée ; artefact `evidence/input_comparison_2026-12-02.json` (sendinput et hid : 1 appel par courbe contre 60, soit −98,33 %). Le mode dit si la mesure est simulée (`--dry-run`) ou réelle. *Mesure réelle sur machine dédiée toujours à faire : la durée du palier 1 en dry-run est un `sleep`, pas un coût de pilote.*

## Phase 3: Firmware et protocole

- [x] T017 Spécifier le protocole v1 : trame, CRC16, types, MACRO, ACK/NACK, séquence. *Fait — `src/bot/input/protocol.py` fait foi, doc à recopier en T044.*
- [x] T018 `tools/hid_sim.py` : simulateur de firmware (mêmes trames, horloge virtuelle) utilisable sans matériel.
- [x] T019 `tests/test_input_protocol.py` : CRC invalide, trame tronquée, retry, dédup de séquence, `RESET`, COBS, keymap.
- [x] T020 `firmware/pico_hid/` : descripteur HID (souris absolue + clavier 6KRO + collection vendor), énumération unique. → source écrite (`firmware/pico_hid/src/main.c`, `src/usb_descriptors.c`, `CMakeLists.txt`). **Non compilée** : la chaîne ARM n'est pas installée ici. Ce qui est vérifié automatiquement, c'est l'absence de divergence de protocole avec l'hôte (`tests/test_firmware_protocol_sync.py`), pas le binaire.
- [x] T021 Firmware : boucle 1 kHz, tampon circulaire 256 trames, watchdog 500 ms, `RESET`, arrêt d'urgence GPIO. → implémenté dans `main.c` (boucle `TICK_US 1000`, `MACRO_BUFFER 256`, `WATCHDOG_MS 500`, `PIN_ESTOP` actif bas). Constantes vérifiées égales à celles du simulateur. **Non exécuté sur carte.**
- [x] T022 Firmware : négociation `HELLO` (version, capacités), `STATS` (cadence, CRC, uptime). → implémenté (`handle_frame`) ; l'hôte ne les envoie pas encore, la réponse est donc prête mais non exercée en boucle fermée. **Non validé sur carte.**
- [x] T023 Firmware : transports USB (CDC + HID brut) **et** réseau UDP, sélection sans reflash. → HID brut implémenté (`tud_hid_set_report_cb`) ; la variante réseau est liée conditionnellement au SDK (`CMakeLists.txt`, `PICO_HID_WIFI`). **Non compilée ni flashée.**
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
- [ ] T034 Mode relatif + asservissement visuel (signal observable) en multi-écran et topologie distante. *Hôte fait : `src/bot/input/servoing.py` (boucles synchrone et asynchrone partageant la même décision), `move_rel` ajouté à SendInput et au recorder, point d'entrée `ActionController.move_relative_to` ; 14 tests sur écran simulé (facteur d'échelle, latence de capture, origine négative, échecs nommés). **Vérification multi-écran réelle à faire** : elle exige une capture live.*
- [x] T035 Test : après changement de résolution simulé, l'action est refusée jusqu'à recalibration (`StaleCalibrationError`).

## Phase 6: Palier Interception (transitoire)

- [x] T036 `src/bot/input/backends/interception.py` (ctypes). **Sans filtrage** : seul `interception_send` est utilisé, donc aucune entrée physique n'est consommée.
- [x] T037 Contrôle de santé au boot : `interception.dll` ou contexte absent → `BackendUnavailableError` avec la procédure d'installation.
- [x] T038 Test de propriété : aucun appel à `interception_set_filter`/`interception_receive` sur 15 tests ; clic et frappe envoyés via `interception_send`.
  *Reste manuel* : vérifier sur une machine avec le pilote réel qu'un hook bas niveau de test ne voit pas `INTERCEPTION_KEY_INJECTED`.

## Phase 7: Validation et durcissement

- [x] T039 Fault injection (`tests/test_input_faults.py`) : coupure du lien, pertes de trames, NACK répétés, arrêt d'urgence, watchdog pendant une macro → aucune entrée restée enfoncée.
- [x] T040 `tests/test_input_hil.py` (marqueur `hil`) : coins à ±2 px, macro de 60 pas, 1 000 clics, deux transports. S'ignore proprement sans matériel.
- [x] T041 Benchmark : `scripts/measure_input_baseline.py`, preuve `evidence/input_baseline_2026-12-02.json`.
- [x] T042 Falsification : watchdog désactivé → `test_watchdog_releases_after_silence` échoue ; restauré. Gardes CRC, séquence et calibration périmée également falsifiées.
- [x] T043 `pytest -q` complet vert (6 528 passed, 11 skipped, dont 7 HIL sans matériel) ; `ruff` vert sur tout le périmètre 021.

## Phase 8: Documentation, configuration, exploitation

- [x] T044 `docs/hid_bridge.md` réécrit : échelle des paliers, état réel, firmware encore à écrire.
- [x] T045 `docs/input-injection.md` : installation, calibration, arrêt d'urgence, diagnostic, retour arrière.
- [x] T046 `config.example.json` : `bot.input.*` documenté. `config.json` local inchangé (défaut `win32`), donc aucune synchronisation nécessaire.
- [x] T047 `docs/PLANS_REGISTRY.md` : spec 021 inscrite en « Partiel » avec sa preuve et ce qui reste ; le codec n'est pas passé en Rust (aucune ligne).
- [x] T048 Commit et push ; CI verte (suite `hil` exclue par défaut). *vérifiée sur `b6eac70` : Python CI, Rust et Refonte V2 vertes ; 6 commits poussés.*

## Critère de fin

- [x] D1–D3 tranchées (fait) ; D4 tranchée ou explicitement ajournée avec décision écrite. *D4 reste ouverte et documentée : bloquante avant mise en service réelle.*
- [x] SC-001 à SC-005 mesurés sur la partie logicielle ; preuve dans `evidence/`. SC-001 et SC-003 (matériel) restent à confirmer en HIL.
- [x] Un seul chemin d'injection actif par configuration, fail-closed, sans fallback.
- [x] `pytest -m "not hil"` vert sans matériel ; `hil` requiert la carte.
- [x] Docs et `config.example.json` décrivent l'état réel.
- [x] CI verte sur le commit poussé. *Python CI, Rust et Refonte V2 vertes sur `b6eac70`.*
