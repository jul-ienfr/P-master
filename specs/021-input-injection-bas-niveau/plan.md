# Implementation Plan: Injection d'entrées au niveau matériel

**Branch**: `021-input-injection-bas-niveau` | **Date**: 2026-12-02 | **Spec**: `specs/021-input-injection-bas-niveau/spec.md`

**Input**: `specs/021-input-injection-bas-niveau/spec.md`

**Statut**: Brouillon — D1–D3 tranchées le 2026-12-02 (topologies toutes
possibles, RP2040 + TinyUSB, Interception inclus). D4 (conformité) reste
ouverte ; elle ne bloque pas les Phases 1–2.

## Summary

Sortir l'injection d'entrées du user-mode Windows en descendant l'échelle des
paliers jusqu'au périphérique HID matériel, derrière le contrat `InputBackend`
existant. Le cœur du plan est de faire rejouer la cinématique par le
périphérique (macro horodatée à 1 ms) au lieu de la piloter point par point
depuis Python, puis d'ajouter les garanties de sûreté (watchdog, arrêt
d'urgence, fail-closed) que le chemin actuel n'a pas.

## Technical Context

**Language/Version**: Python 3.11 (hôte, runtime), C/RP2040 SDK + TinyUSB
(firmware), Rust stable non requis ici
**Primary Dependencies**: `pyserial` (transport série), `ctypes` (Interception),
aucune dépendance nouvelle pour le transport HID brut (Windows le fournit) ;
côté carte, TinyUSB (USB) et `lwip`/CYW43 ou W5500 (réseau)
**Storage**: `config.json` (`bot.humanization.input_backend`, `bot.input.*`),
`config/keymaps/*.json`
**Testing**: `pytest` + simulateur de firmware ; tests `hil` séparés
**Target Platform**: Windows 11 (hôte et cible locale), firmware agnostique
**Performance Goals**: p95 commande → USB ≤ 10 ms local / ≤ 25 ms réseau ;
cadence de macro p95 ±2 ms ; ≥ 1 000 reports/s en mouvement
**Constraints**: fail-closed (aucun fallback), clavier/souris jamais bloqués,
un seul backend actif, kill switch physique
**Scale/Scope**: ~6 modules Python, 1 firmware, 1 simulateur, ~1 protocole

## Constitution Check

| Principe | Statut | Justification |
|---|---|---|
| II. Rust-first | PASS | L'injection est une E/S pilotée par le matériel et l'ordonnancement, pas un cœur déterministe. Le codec du protocole et la conversion de keymap peuvent être portés en Rust plus tard sans changer le contrat. |
| III. Budgets de latence | PASS | SC-003 fixe des SLO chiffrés, mesurés par le backend et publiés dans les métriques. |
| IV. Fail-closed | PASS | Backend unhealthy → blocage d'action ; watchdog ; arrêt d'urgence ; aucun fallback. |
| V. Contrats typés | PASS | `InputBackend` v2 + `HidFrame`/`HidMacro` typés, une implémentation par palier. |
| VI. Test-first | PASS | Simulateur de firmware sans matériel ; tests `hil` isolés ; falsification du watchdog et du CRC. |
| VII. Sécurité et conformité | **À TRANCHER (D4)** | §VII interdit un « mécanisme d'évasion de détection ». Le périmètre proposé est la fidélité du flux d'entrée (Raw Input, topologie distante, latence, fiabilité). Toute finalité de non-détection exige un amendement écrit avant implémentation. |
| VIII. Observabilité | PASS | Latence p50/p95/p99, NACK/CRC, état du périphérique, cadence de macro. |
| IX. Source unique | PASS | Un backend par palier, sélection explicite ; le mode ghost reste isolé et désactivé. |

## Décisions d'architecture

1. **Le périphérique rejoue le geste, l'hôte décrit le geste.** L'hôte calcule
   la courbe (Bézier + minimum-jerk + hover + overshoot, déjà écrit) et
   l'envoie en une macro `(dt_ms, type, params)`. Le firmware rejoue à 1 kHz.
   C'est ce qui supprime la gigue et ce qui rend le palier matériel utile.
2. **Le transport est un paramètre, pas le backend.** Le même `HidBackend`
   parle à trois transports : série USB (CDC), HID brut (collection
   *vendor-defined*), et réseau UDP/TCP. Le backend ne connaît que des trames.
3. **Aucun fallback, jamais.** Un palier indisponible est une erreur de boot ;
   une perte en session est une pause d'action. C'est la règle déjà posée par
   le switch `hid` actuel (`ValueError` au boot).
4. **Le keymap appartient à la cible.** Le firmware reste agnostique du layout :
   l'hôte envoie des usages HID, la cible applique son layout. Le keymap
   (`config/keymaps/azerty.json`, `qwerty.json`) est un fichier suivi.
5. **Le mode relatif est le défaut en multi-écran.** L'absolu HID se projette
   mal au-delà de l'écran principal ; l'asservissement visuel (bouger, capturer,
   corriger via un signal observable : surbrillance de bouton, changement
   d'état) est le mode fiable. L'absolu reste le mode par défaut en mono-écran.
6. **Interception est un palier transitoire, pas la cible.** Il sert à valider
   la chaîne et le keymap sans matériel, et il est explicitement déconseillé
   comme solution finale.
7. **Une seule carte, trois topologies, aucun reflash.** Les trois topologies
   étant toutes voulues selon le moment, le firmware expose USB (série + HID
   brut) **et** réseau, et le transport actif se choisit à l'exécution. C'est
   ce qui justifie un **Pico W** (RP2040 + Wi-Fi) plutôt qu'un Pico nu : sans
   réseau, la topologie VM sans passthrough redevient impossible. Un module
   W5500 (Ethernet filaire) reste l'option si le Wi-Fi s'avère trop instable.
   Corollaire : l'hôte ne doit jamais présumer d'un transport — il découvre la
   carte sur les trois canaux et prend le premier qui répond.

## Protocole cible (v1)

Trame binaire, boutisme petit :

```
0  2  magic    0x504B ("PK")
2  1  version  1
3  1  type
4  2  seq
6  2  len      longueur du payload
8  N  payload
8+N 2 crc16    CRC16-CCITT sur version..payload
```

Types : `HELLO`(0x01), `MOVE_ABS`(0x02, x/y u16 0–32767), `MOVE_REL`(0x03,
dx/dy i16), `BUTTON`(0x04, masque u8, état u8), `KEY`(0x05, usage u8, mod u8,
état u8), `MACRO`(0x07, compte u16 puis pas `dt_ms u8, kind u8, a u16, b u16`),
`PING`(0x08), `RESET`(0x09, relâche tout), `ACK`(0x0A, seq), `NACK`(0x0B, seq,
code), `STATS`(0x0C, latence, CRC, uptime).

Framing : COBS sur série, rapport HID de 63 octets utiles en mode HID brut,
datagramme UDP direct en réseau. Retry host : 50 ms, 3 tentatives, uniquement
sur les commandes idempotentes ; les clics et frappes sont dédupliqués par
séquence côté firmware.

Transport | Débit | Latence typique | Usage
---|---|---|---
Série USB (CDC) | ~1 Mbit/s | < 2 ms | même hôte, passthrough simple
HID brut (page 0xFF00) | 64 Ko/s | < 2 ms | même hôte, sans pilote ni COM
Réseau UDP (Wi-Fi/Ethernet) | ~1–10 Mbit/s | 1–10 ms | VM, machine distante, multi-topologie

Le réseau est le transport de référence pour couvrir **les trois topologies
avec une seule carte** : il fonctionne aussi bien en local qu'en VM exposée
sur le réseau ou en machine distante. USB reste le chemin le plus rapide et
le plus sûr quand la carte est physiquement sur l'hôte.

## Structure du code

```text
src/bot/input/
├── __init__.py            # sélection du backend depuis la config (fail-closed)
├── contract.py            # InputBackend v2, HidFrame, HidMacro, Keymap
├── keymap.py              # caractère -> (usage HID, modificateurs), layouts
├── calibration.py         # écran <-> plage HID, invalidation, persistance
├── transport.py           # série / hidapi / réseau, framing COBS
├── backends/
│   ├── win32.py           # palier 1 (déplacé depuis action_controller)
│   ├── sendinput.py       # palier 2, lot atomique + scan codes
│   ├── interception.py    # palier 3, ctypes sur interception.dll
│   ├── hid.py             # palier 4, matériel
│   └── recorder.py        # rejeu et tests (enregistre/relit des trames)
src/bot/action_controller.py   # consomme le contrat v2, plus d'appels directs
src/bot/humanization.py        # parse bot.input.* et valide le backend
firmware/pico_hid/             # TinyUSB : HID composite + collection vendor
tools/hid_sim.py               # simulateur de firmware (transport virtuel)
config/keymaps/{azerty,qwerty}.json
tests/test_input_contract.py
tests/test_input_keymap.py
tests/test_input_protocol.py   # CRC, séquence, dédup, retry
tests/test_input_backends.py   # chaque palier, mocké
tests/test_input_hil.py        # marqueur hil, matériel requis
docs/hid_bridge.md             # réécrit : paliers, protocole, firmware, e-stop
docs/input-injection.md        # NOUVEAU : guide opérateur et calibration
```

**Structure Decision**: l'injection sort de `action_controller.py` (déjà 1 100
lignes) vers `src/bot/input/`, un paquet par responsabilité ; `ActionController`
ne garde que la cinématique et le call-site.

## Ordre d'exécution

### Phase 0 — Décisions et mesures

D1–D3 sont tranchées. Reste D4 (conformité), qui ne bloque pas les Phases 1–2.
Mesurer la base actuelle : latence réelle des mouvements, jitter des
`asyncio.sleep`, cadence effective, marqueurs d'injection observés via un hook
bas niveau de test. Sans cette base, aucun gain n'est démontrable.

### Phase 1 — Contrat v2 et refactor neutre (logiciel pur)

Extraire `InputBackend` vers `src/bot/input/` ; ajouter `move_abs`, `move_rel`,
`button`, `key`, `flush`, `health`, `close`. Router tous les call-sites
(`ActionController`, clic time-bank de `runtime/loop.py`) par le contrat.
`RecorderBackend` pour les tests. **Aucun changement de comportement** : les
tests existants restent verts avant toute nouvelle fonctionnalité.

### Phase 2 — Palier SendInput

`SendInputBackend` : lot atomique (un seul appel `SendInput` par image de
mouvement), scan codes (`KEYEVENTF_SCANCODE`), absolu *virtual desktop*,
`KEYEVENTF_EXTENDEDKEY` pour les touches étendues. Gain immédiat sans matériel,
et base de comparaison pour mesurer ce que le palier 4 apporte réellement.

### Phase 3 — Matériel : firmware et protocole

- Firmware RP2040 **Pico W** (TinyUSB) : souris absolue + clavier 6KRO +
  collection vendor pour les commandes, énumération en un seul périphérique,
  reboot double-tap pour le bootloader.
- Transports embarqués : USB (série CDC + HID brut) et réseau (UDP, Wi-Fi
  CYW43 ; W5500 filaire en variante). Sélection par configuration au boot ou
  par commande, **sans reflash** (FR-013). Un léger pont TCP↔USB côté hôte
  reste possible pour les cas où la carte est capturée par un passthrough.
- Boucle 1 kHz, tampon circulaire de 256 trames, watchdog 500 ms, `RESET`
  relâche tout, bouton d'arrêt d'urgence optionnel sur GPIO.
- Simulateur `tools/hid_sim.py` avant la carte : la même logique de trame est
  testée en Python, ce qui permet d'écrire la suite de tests sans matériel.

### Phase 4 — Backend HID hôte

Transport, framing COBS, retry/dédup, métriques, reconnexion. Projection
absolue (0–32767) via `Calibration`. Conversion du texte en usages HID via
`Keymap`. Intégration dans la sélection de backend (le `ValueError` actuel
devient un vrai backend).

### Phase 5 — Calibration et asservissement

Mono-écran : projection absolue + vérification de position. Multi-écran et
cible distante : mode relatif + asservissement visuel sur un signal observable
(surbrillance de bouton au survol, changement d'état de la bet box). Mode
calibration manuel : l'opérateur valide trois ancres, la transformation est
persistée avec écran/résolution et invalidée à tout changement.

### Phase 6 — Palier Interception (D3 = oui, transitoire)

`InterceptionBackend` par `ctypes`, script d'installation/désinstallation,
contrôle de santé au boot, refus explicite si le pilote manque. Aucune
suppression d'entrées physiques : pass-through par défaut.

### Phase 7 — Validation et durcissement

Tests de protocole (CRC, séquence, dédup, retry, trame tronquée), tests de
fault injection (coupure, NACK 10 %, arrêt d'urgence), tests HIL, benchmark de
latence et de cadence, falsification (désactiver le watchdog → un test doit
échouer en nommant le cas).

### Phase 8 — Documentation, config, exploitation

Réécrire `docs/hid_bridge.md`, écrire `docs/input-injection.md` (installation,
calibration, arrêt d'urgence, diagnostic), ajouter `bot.input.*` à
`config.example.json`, procédure de retour arrière (repasser à `win32`).

## Décisions (état)

- **D1 — tranchée** : les trois topologies sont possibles selon le moment →
  transport configurable, découverte sur les trois canaux, calibration absolue
  et asservie.
- **D2 — tranchée** : RP2040 + TinyUSB (Pico W pour le réseau).
- **D3 — tranchée** : Interception inclus, transitoire.
- **D4 — ouverte** : conformité §VII ; non bloquante pour les Phases 1–2,
  bloquante avant toute mise en service réelle.

## Risques

| Risque | Atténuation |
|---|---|
| Clavier/souris cible bloqués par une macro interrompue | Watchdog 500 ms, `RESET`, arrêt d'urgence, pass-through par défaut |
| Passthrough USB en VM (port COM perdu) | Transport réseau par défaut en topologie VM |
| Calibration fausse ou périmée (déplacement, DPI, écran) | Invalidation à chaque changement, recalibration obligatoire, mode relatif |
| Empreinte du périphérique (VID/PID, descripteurs) | FR-010 : identité configurable et documentée ; décision D4 |
| Latence réseau (Wi-Fi, UDP) | Filaire privilégié, dédup par séquence, position finale garantie |
| Complexité du pilote noyau (signature, HVCI) | Palier P3 transitoire, jamais par défaut ; script d'installation/désinstallation et contrôle de santé au boot ; revu à chaque mise à jour Windows |
| Wi-Fi instable en topologie réseau | Filaire W5500 en variante, dédup par séquence, position finale garantie |
| Hôte qui présume un transport | Découverte sur les trois canaux, premier qui répond gagne ; le transport actif est journalisé |
| Dérive du firmware non testé | Simulateur en CI, HIL avant mise en service, version de firmware négociée au `HELLO` |
| Coût et délai d'approvisionnement | Le plan reste exécutable jusqu'à la Phase 2 sans matériel |

## Critère de fin

- SC-001 à SC-005 du `spec.md` mesurés et publiés.
- Un seul chemin actif par configuration, sélectionné au boot, fail-closed.
- `pytest` complet vert sans matériel ; suite `hil` verte avec matériel.
- `docs/hid_bridge.md` et `docs/input-injection.md` décrivent l'état réel.
- `config.example.json` et `config.json` synchronisés.
