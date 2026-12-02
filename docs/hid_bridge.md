# Pont HID — échelle des paliers d'injection d'entrées

> **Statut (2026-12-02)** : paliers 1 (`win32`), 2 (`sendinput`) et 4 (`hid`)
> implémentés côté logiciel (transport, protocole, calibration, keymap,
> simulateur de firmware). Le **firmware C** de la carte reste à écrire
> (Phase 3, tâches T020–T022). Le palier 3 (`interception`) est refusé au boot
> avec un message explicite — jamais de fallback silencieux. Le plan complet
> est dans
> [`specs/021-input-injection-bas-niveau/`](../specs/021-input-injection-bas-niveau/plan.md).
>
> **Emplacement du code** : `src/bot/input/` (contrat, fabrique, backends,
> protocole, transport, calibration, keymap), `tools/hid_sim.py` (firmware
> simulé). `src/bot/action_controller.py` réexporte le contrat pour les
> call-sites historiques ; il ne contient plus d'appel Win32 direct.

## Échelle des paliers

| Palier | Valeur `input_backend` | Mécanisme | État |
|---|---|---|---|
| 0 | — (`ghost_clicks_enabled`) | `SendMessage` WM_* | isolé, désactivé par défaut |
| 1 | `win32` | `SetCursorPos` / `mouse_event` / `keybd_event` | **implémenté**, défaut |
| 2 | `sendinput` | `SendInput` en lot + scan codes + Unicode | **implémenté** |
| 3 | `interception` | pilote filtre noyau | refusé au boot |
| 4 | `hid` | périphérique USB réel (RP2040) | **implémenté** (firmware à écrire) |

## Contrat à respecter : `InputBackend`

Défini dans `src/bot/input/contract.py` (réexporté par
`src/bot/action_controller.py`) :

```python
class InputBackend(Protocol):
    async def move_to(self, x: int, y: int) -> None: ...
    async def press(self, vk: int) -> None: ...
    async def release(self, vk: int) -> None: ...
    async def type_char(self, ch: str) -> bool: ...   # shift-state géré, False si non mappé
```

`Win32Backend` (défaut) encapsule déjà `SetCursorPos` / `mouse_event` /
`keybd_event`. Les primitives absolues (`mouse_down_abs`, `mouse_up_abs`,
`get_cursor_pos`) sont des extensions concrètes utilisées par le clic.

`SendInputBackend` (palier 2) ajoute `move_batch(points)` : toute la courbe en
un seul appel `SendInput`, `type_char` par point de code Unicode (indépendant
du layout), et `close()` qui relâche les touches et boutons encore actifs.

Pour brancher le HID plus tard :

1. écrire `HidBackend(InputBackendV2)` dans
   `src/bot/input/backends/hid.py` (transport série / HID brut / réseau) ;
2. l'ajouter à `IMPLEMENTED_BACKENDS` (`src/bot/input/contract.py`) et à
   `build_backend` (`src/bot/input/factory.py`) ;
3. rien d'autre : `ActionController`, gate_flow et la boucle runtime ne
   connaissent que le contrat.

## Matériel retenu : RP2040 + TinyUSB (D2, 2026-12-02)

- Cible retenue contre Pro Micro (mémoire et débit limités), KMBox Net (aucun
  contrôle du firmware) et PiKVM (latence vidéo incompatible avec la boucle
  vision).
- HID composite : souris absolue + clavier 6KRO + collection *vendor-defined*.
- **Pico W** pour le transport réseau : les trois topologies (même hôte,
  hôte→VM, machine distante) doivent rester possibles sans reflash (D1).
- Le firmware rejoue une **macro horodatée** à 1 kHz ; l'hôte n'envoie pas
  chaque pas en temps réel.

## Autres solutions matérielles (comparaison)

### Arduino Pro Micro / Leonardo (~5 €)

- Émulation USB HID native (ATmega32U4) : la VM voit un vrai clavier/souris.
- Liaison série COM depuis l'hôte (baud 115200 suffisant).
- Limite : débit et mémoire réduits ; suffisant pour move/click/type, pas pour
  une collection vendor riche ni le réseau.

### KMBox / KMBox Net

- Boîtier dédié plug-and-play, liaison réseau (KMBox Net) ou USB.
- Plus cher (~30–60 €), latence réseau faible, protocole fournisseur.
- Intérêt : pas de firmware à maintenir ; limite : aucune maîtrise du
  comportement interne.

## Protocole série cible (esquisse pour le sketch Arduino)

Trames ASCII terminées par `\n`, checksum XOR sur les champs :

```
M,<x>,<y>,<ck>\n        # move absolu écran
P,<vk>,<ck>\n           # press touche / bouton (convention vk Win32)
R,<vk>,<ck>\n           # release
T,<charcode>,<shift>,<ck>\n   # frappe caractère complète
```

- `<ck>` = XOR des octets précédents de la trame, en hexadécimal.
- Accusé de réception `OK\n` / `ERR,<raison>\n` ; timeout hôte 50 ms puis retry.
- Le mapping caractère → (vk, shift) reste **côté hôte** (`VkKeyScanEx`) afin
  que le firmware reste agnostique du layout.

## Contrainte VirtualBox

Passer-through USB de l'Arduino vers la VM :
`Périphériques → USB → attacher [Arduino Pro Micro]` (filtre USB permanent
recommandé). Le port COM côté hôte disparaît une fois attaché à la VM : faire
parler le backend via un TCP→COM bridge (ex. `socat`/`com2tcp`) si l'hôte doit
garder la main, sinon exécuter le bot dans la VM avec le port natif.
