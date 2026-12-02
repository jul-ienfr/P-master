# Firmware carte d'injection — RP2040 + TinyUSB

Carte qui se présente comme un **périphérique HID composite** : souris absolue,
clavier 6KRO, et une collection *vendor* qui porte le protocole de l'hôte.

## Ce que fait ce firmware

| Élément | Source |
|---|---|
| Périphérique composite (une seule énumération) | `src/usb_descriptors.c` |
| Descripteurs de rapport (souris, clavier, vendor) | `src/main.c` |
| Protocole (trames, CRC, ACK/NACK, statistiques) | `src/main.c` |
| Boucle 1 kHz, tampon de macros, watchdog | `src/main.c` |
| Arrêt d'urgence GPIO (`PIN_ESTOP`, actif bas, pull-up) | `src/main.c` |

Le comportement attendu est décrit à l'exécutable par le simulateur
[`tools/hid_sim.py`](../../tools/hid_sim.py), qui sert de référence : mêmes
trames, même déduplication par séquence, même watchdog, même `RESET`.

## Ce que ce firmware ne fait pas

Aucune dissimulation, aucun contournement : pas de masquage de pilote, pas de
falsification d'identité, pas d'anti-cheat. C'est le hors-périmètre explicite de
la spec 021, et `tests/test_firmware_protocol_sync.py` échoue si l'un de ces
motifs apparaît dans le source.

## Compiler

Prérequis : Pico SDK 2.x, `arm-none-eabi-gcc`, CMake ≥ 3.13.

```bash
export PICO_SDK_PATH=/chemin/vers/pico-sdk
mkdir -p build && cd build
cmake .. -DPICO_BOARD=pico
make -j
```

Sortie : `build/pico_hid.uf2`, à copier sur la carte en mode BOOTSEL.

Variante réseau (Pico W, UDP) : `-DPICO_BOARD=pico_w`. Le lien Wi-Fi est activé
seulement si le SDK expose `pico_cyw43_arch` (voir `CMakeLists.txt`).

**Ce firmware n'est pas compilé en CI** : la chaîne ARM n'y est pas installée.
Ce qui est vérifié automatiquement, c'est la seule chose qui casse en silence —
une constante de protocole qui diverge entre le C et `src/bot/input/protocol.py`.
C'est le rôle de `tests/test_firmware_protocol_sync.py` (10 tests, falsifiés).

## Broches

| Broche | Usage |
|---|---|
| GP15 | Arrêt d'urgence, entrée, pull-up, actif bas |

## Limites connues

- Le firmware n'a jamais été exécuté sur une carte : écrit contre le protocole
  et le simulateur, non validé en HIL (tâche T025 de la spec 021).
- Le descripteur USB n'a pas été relu par un outil de validation HID.
- La variante réseau dépend du SDK et n'a pas été compilée.
