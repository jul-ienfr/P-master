# ADR-002 — Palier d'injection des entrées (souris, clavier)

**Statut :** Accepté pour D1–D3, D4 en attente
**Date :** 2 décembre 2026
**Décideur :** opérateur
**Specs liées :** `021-input-injection-bas-niveau`

## Contexte

Le runtime injecte aujourd'hui ses entrées par `SetCursorPos` / `mouse_event` /
`keybd_event` (`src/bot/action_controller.py`, `Win32Backend`), avec un mode
ghost `SendMessage` désactivé par défaut. Le contrat `InputBackend` existe
depuis la spec d'humanisation et `input_backend = "hid"` lève volontairement une
erreur au boot (`docs/hid_bridge.md`).

Trois limites rendent ce palier insuffisant :

1. La cinématique est pilotée point par point depuis Python : un appel système
   et un `asyncio.sleep(1/60)` par pas, donc une cadence soumise à
   l'ordonnanceur, pas au geste voulu.
2. `mouse_event` et `keybd_event` sont obsolètes et marquent les événements
   comme injectés ; `SetCursorPos` n'affecte pas les clients en Raw Input.
3. Rien ne garantit qu'une touche soit relâchée si la frappe est interrompue.

## Décision

### D1 — Les trois topologies restent possibles

Le client peut être sur la même machine que le bot, dans une VM, ou sur une
machine distincte, selon le moment. **Le transport est donc un paramètre
d'exécution, jamais un choix figé au moment du build.** L'hôte découvre la
carte sur les trois canaux et retient le premier qui répond ; le transport
actif est journalisé.

Conséquence directe : la calibration doit exister en **absolu** (mono-écran,
projection 0–32767) **et** en **relatif avec asservissement visuel**
(multi-écran, cible distante), parce que l'absolu HID se projette mal au-delà
de l'écran principal.

### D2 — RP2040 + TinyUSB

Retenu contre Pro Micro (mémoire et débit limités), KMBox Net (aucun contrôle
du firmware, dépendance à un protocole propriétaire) et PiKVM (latence vidéo
inacceptable pour la boucle vision).

Le firmware est un HID composite : souris absolue, clavier 6KRO, et une
collection *vendor-defined* pour les commandes. La variante **Pico W** apporte
le réseau (Wi-Fi CYW43), nécessaire pour la topologie VM sans passthrough ;
W5500 filaire reste l'option si le Wi-Fi s'avère instable.

### D3 — Interception inclus, en transitoire

Le pilote filtre noyau sert à valider la chaîne, le keymap et la latence sans
attendre la carte. Il n'est **jamais** le chemin par défaut, exige un script
d'installation/désinstallation et un contrôle de santé au boot, et doit être
revu à chaque mise à jour majeure de Windows.

### Le principe qui structure tout le reste

**Le périphérique rejoue le geste ; l'hôte décrit le geste.** La courbe
(Bézier + minimum-jerk + hover + overshoot) est calculée côté hôte puis envoyée
en une macro horodatée `(dt_ms, type, params)` ; le firmware rejoue à 1 kHz.
C'est ce qui supprime la gigue et ce qui rend le palier matériel utile — sans
ce point, un HID piloté point par point depuis Python ne fait que déplacer le
problème.

## Alternatives rejetées

| Alternative | Raison du rejet |
|---|---|
| Pilote noyau custom comme cible | Plus fragile (signature, HVCI, Secure Boot), plus visible et plus coûteux à maintenir qu'un vrai périphérique USB. Le noyau n'est pas le plancher. |
| `SendInput` seul | Gain réel (lot atomique, scan codes) mais reste en user-mode et marqué injecté. Conservé comme **palier 2**, exécutable sans matériel. |
| Rester sur `mouse_event`/`keybd_event` | Obsolètes, marqués injectés, cadence dégradée par l'ordonnanceur Python. |
| Choix figé d'une topologie | D1 : les trois doivent rester possibles. |

## Conséquences

- Nouveau paquet `src/bot/input/` (contrat v2, transports, keymap, calibration,
  un backend par palier) ; `ActionController` ne garde que la cinématique.
- Protocole binaire versionné : magic, séquence, CRC16, ACK/NACK, `MACRO`,
  déduplication par séquence, `RESET`.
- Keymap **de la cible** (AZERTY/QWERTY en JSON), plus `VkKeyScanEx` de l'hôte.
- Watchdog 500 ms et arrêt d'urgence : aucune touche ni bouton ne reste enfoncé.
- Aucun fallback : un palier indisponible est une erreur de boot ou une pause
  d'action explicite.

## Point ouvert — D4 (conformité)

La constitution §VII interdit d'intégrer « de mécanisme d'évasion de détection
ou de contournement de sécurité ». Le présent ADR et la spec `021` sont cadrés
sur la **fidélité du flux d'entrée** : compatibilité Raw Input/DirectInput,
topologie distante et virtualisée, latence, fiabilité du relâchement, arrêt
d'urgence. Ils excluent explicitement la dissimulation du processus, du pilote,
de la VM ou de la capture.

Toute finalité de non-détection, ou toute fonctionnalité orientée vers elle,
exige une décision écrite et une révision de la constitution **avant**
implémentation. Cette décision est bloquante avant toute mise en service réelle,
pas avant les Phases 1–2 (logiciel pur, sans matériel).
