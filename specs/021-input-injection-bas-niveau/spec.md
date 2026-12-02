# Feature Specification: Injection d'entrées au niveau matériel

**Feature Branch**: `021-input-injection-bas-niveau`

**Created**: 2026-12-02

**Status**: Phases 1–8 livrées (02/12/2026) — 45/56 tâches cochées. **Restent ouverts** : D4 (conformité, décision opérateur), le firmware RP2040 (T020–T023, matériel requis) et les vérifications HIL/live (T025, T034). Le palier `win32` reste le défaut de configuration ; les paliers `sendinput`, `interception` et `hid` existent et sont sélectionnables par `humanization.input_backend`.

**Input**: « passer au plus bas niveau possible les mouvements de souris et les frappes de clavier »

**Décisions actées le 2026-12-02** : D1 = **les trois topologies doivent
rester possibles** (même hôte, hôte→VM, machine distante) — le transport est
donc un paramètre, jamais un choix figé ; D2 = **RP2040 + TinyUSB** ; D3 =
**palier noyau Interception inclus**, en transitoire.

## Contexte

Le chemin d'exécution actuel est unique : `ActionController` →
`Win32Backend` (`SetCursorPos`, `mouse_event`, `keybd_event`), avec un mode
ghost `SendMessage` derrière `bot.ghost_clicks_enabled`. Le protocole
`InputBackend` existe depuis la spec d'humanisation, et
`bot.humanization.input_backend = "hid"` lève volontairement une erreur.

### Ce que « plus bas niveau » veut dire

Les paliers réels, du plus haut au plus bas :

| Palier | Mécanisme | Portée |
|---|---|---|
| 0 | Messages de fenêtre (`SendMessage` WM_*) | Un contrôle, pas un périphérique |
| 1 | API Win32 legacy (`SetCursorPos`, `mouse_event`, `keybd_event`) | État actuel |
| 2 | `SendInput` (scan codes, lot atomique, absolu virtual-desktop) | User-mode, marqueur d'injection |
| 3 | Pilote filtre noyau (Interception, filtre `kbdclass`/`mouclass`) | Sous les hooks user-mode |
| 4 | Périphérique HID matériel (Arduino/RP2040/KMBox) | **Plancher réel : sous l'OS** |
| 5 | KVM externe (PiKVM : HDMI + USB HID) | Hors de la machine cible |

Deux constats structurent le plan :

1. **Le noyau n'est pas le plancher.** Un pilote custom est plus complexe,
   plus fragile (signature, HVCI, Secure Boot) et plus visible qu'un vrai
   périphérique USB. Le palier 4 est à la fois plus bas et plus simple.
2. **Le palier d'injection n'est pas le seul maillon.** La capture (WGC,
   duplication, HDMI), le processus, la fenêtre et la topologie VM restent des
   surfaces indépendantes. Ce plan ne traite que le flux d'entrée.

### Limites du chemin actuel

- Chaque point de la courbe de Bézier est un appel système suivi d'un
  `asyncio.sleep(1/60)` : la cadence réelle dépend de l'ordonnanceur Python,
  pas du mouvement voulu.
- `mouse_event` et `keybd_event` sont obsolètes et portent
  `LLMHF_INJECTED`/`LLKHF_INJECTED` ; ils ne produisent aucun report HID.
- `SetCursorPos` ne déplace pas le curseur sur les clients qui utilisent
  Raw Input ou un curseur capturé.
- Les coordonnées absolues HID ne se projettent pas comme les pixels : il faut
  une calibration et une géométrie multi-écran.
- Le mapping clavier est fait avec `VkKeyScanEx` du **layout de l'hôte**, alors
  que le périphérique matériel envoie des usages HID interprétés par le
  **layout de la cible**.
- Aucun watchdog : une trame perdue en cours de frappe peut laisser une touche
  enfoncée.
- Les topologies VM et machine distante ne sont pas couvertes : le passthrough
  USB fait disparaître le port COM de l'hôte.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Un seul backend d'entrée, sélectionné par configuration (Priority: P1)

En tant qu'opérateur, je veux choisir le palier d'injection dans `config.json`
et obtenir un démarrage fail-closed si le palier demandé est indisponible,
afin qu'aucune action ne parte par un chemin différent de celui que j'ai choisi.

**Why this priority**: sans contrat unique et sans refus explicite, un backend
manquant retombe silencieusement sur Win32 et le choix de configuration devient
mensonger.

**Independent Test**: démarrer avec chaque valeur de `input_backend` et vérifier
soit l'initialisation du backend attendu, soit une erreur explicite au boot.

**Acceptance Scenarios**:

1. **Given** `input_backend="hid"` et aucun périphérique connecté, **When** le
   runtime démarre, **Then** le boot échoue avec un message nommant le port ou
   l'IP attendue, et aucune action n'est exécutée.
2. **Given** `input_backend="win32"`, **When** le runtime démarre, **Then** le
   comportement actuel est strictement conservé.
3. **Given** un backend qui devient indisponible en cours de session, **When**
   une action est demandée, **Then** la porte d'action bloque et le runtime
   passe en pause, sans fallback.

---

### User Story 2 - Le geste est rejoué par le périphérique, pas par l'hôte (Priority: P1)

En tant qu'opérateur, je veux que la cinématique du mouvement (points, délais,
overshoot, hover) soit envoyée en une trame et rejouée à cadence fixe par le
périphérique, afin que la gigue de l'ordonnanceur et du réseau ne déforme plus
le geste.

**Why this priority**: c'est le gain principal du matériel. Sans lui, un HID
piloté point par point depuis Python reproduit les défauts du chemin actuel.

**Independent Test**: envoyer un mouvement de 60 pas sur 400 ms et mesurer
côté périphérique l'écart maximal entre les instants d'émission prévus et
réels ; vérifier que la position finale est exacte.

**Acceptance Scenarios**:

1. **Given** un mouvement de 400 ms, **When** la trame est rejouée, **Then**
   l'écart de cadence p95 est ≤ 2 ms et la position finale est celle demandée.
2. **Given** une trame de clic, **When** elle est rejouée, **Then** le down et
   le up sont séparés par la durée demandée et aucun événement n'est dupliqué.
3. **Given** une coupure du lien en cours de macro, **When** le watchdog
   expire, **Then** toutes les touches et boutons sont relâchés.

---

### User Story 3 - La topologie distante ou virtualisée fonctionne sans passthrough (Priority: P2)

En tant qu'opérateur, je veux piloter le périphérique par le réseau quand la
cible est une VM ou une autre machine, afin de ne pas dépendre du passthrough
USB ni perdre le canal de contrôle.

**Why this priority**: le passthrough USB est la principale source d'échec
opérationnel ; il conditionne l'usage réel en VM.

**Independent Test**: depuis l'hôte, envoyer un clic à un périphérique réseau
et vérifier la réception côté cible ; débrancher le lien et vérifier l'arrêt.

**Acceptance Scenarios**:

0. **Given** une carte flashée une seule fois, **When** l'opérateur passe de
   « même hôte » à « VM » puis à « distante », **Then** seul un paramètre de
   transport change et aucune reprogrammation n'est nécessaire.
1. **Given** un périphérique réseau à 5 ms de latence, **When** un clic est
   envoyé, **Then** l'accusé de réception arrive et la latence p95 reste
   ≤ 25 ms.
2. **Given** une perte de paquets de 1 %, **When** une rafale de mouvements est
   envoyée, **Then** la position finale est correcte et aucun clic n'est
   dupliqué.

---

### User Story 4 - Sécurité opérationnelle du périphérique (Priority: P2)

En tant qu'opérateur, je veux un arrêt d'urgence physique et un relâchement
automatique, afin qu'un bug ou une coupure ne bloque jamais le clavier ou la
souris de la machine cible.

**Why this priority**: un périphérique qui injecte des entrées peut rendre la
machine inutilisable ; c'est un risque concret, pas théorique.

**Independent Test**: couper l'alimentation du lien pendant une frappe et
vérifier qu'aucune touche ne reste enfoncée ; appuyer sur l'arrêt d'urgence et
vérifier que le périphérique cesse d'émettre.

**Acceptance Scenarios**:

1. **Given** une macro de frappe en cours, **When** le heartbeat disparaît
   pendant 500 ms, **Then** le périphérique envoie les releases de toutes les
   touches et boutons actifs.
2. **Given** l'arrêt d'urgence enfoncé, **When** une nouvelle trame arrive,
   **Then** elle est ignorée et un NACK explicite est renvoyé.

---

### User Story 5 - Palier noyau disponible comme option transitoire (Priority: P3)

En tant qu'opérateur, je veux pouvoir utiliser un pilote filtre signé
(Interception) si le matériel n'est pas encore disponible, afin de valider la
chaîne sans attendre la carte.

**Why this priority**: c'est un palier intermédiaire, pas la cible ; il ne doit
pas retarder le matériel ni devenir le chemin par défaut.

**Independent Test**: installer le pilote, sélectionner
`input_backend="interception"`, exécuter un clic et une frappe, puis
désinstaller et vérifier le refus de démarrage.

**Acceptance Scenarios**:

1. **Given** le pilote absent, **When** le backend est sélectionné, **Then**
   le boot échoue avec la procédure d'installation.
2. **Given** le pilote présent, **When** un clic est injecté, **Then** aucun
   événement n'est marqué comme injecté au niveau des hooks bas niveau.

---

### Edge Cases

- Périphérique débranché entre deux actions : pause, pas de fallback, pas de
  clic partiel.
- Changement de résolution, de DPI ou d'écran pendant la session : la
  calibration est invalidée et une recalibration est exigée avant la prochaine
  action.
- Fenêtre cible déplacée : les coordonnées client sont recalculées à chaque
  action ; aucune coordonnée absolue n'est mise en cache entre deux actions.
- Caractère absent du keymap cible : l'action est refusée avant l'envoi, jamais
  remplacée par un caractère approximatif.
- Trame CRC invalide : NACK, pas d'exécution partielle.
- Retry d'un clic : le numéro de séquence est dédupliqué côté firmware.
- Arrêt d'urgence pendant une macro : la macro est tronquée et les touches sont
  relâchées.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: `bot.humanization.input_backend` MUST accepter exactement
  `win32`, `sendinput`, `interception`, `hid` ; toute autre valeur ou tout
  backend indisponible MUST faire échouer le boot, sans fallback.
- **FR-002**: Le contrat `InputBackend` MUST exposer les primitives
  `move_abs`, `move_rel`, `button`, `key`, `flush`, `health`, `close`, en plus
  des primitives existantes conservées pour compatibilité.
- **FR-003**: Le backend HID MUST projeter les coordonnées écran dans la plage
  logique HID (0–32767) et MUST documenter la limite multi-écran ; en
  multi-écran, le mode relatif avec asservissement visuel est le mode par
  défaut.
- **FR-004**: Les caractères MUST être convertis en usages HID (page 0x07)
  selon le layout **de la cible** (`azerty`, `qwerty`, ou fichier JSON), pas
  selon `VkKeyScanEx` de l'hôte.
- **FR-005**: Les mouvements MUST pouvoir être envoyés en macro horodatée
  (pas de 1 ms) et rejoués par le périphérique à cadence fixe ; la position
  finale MUST être garantie même si des pas intermédiaires sont ignorés.
- **FR-006**: Le firmware MUST relâcher toutes les touches et boutons après
  500 ms sans heartbeat, à la déconnexion USB et à l'arrêt d'urgence.
- **FR-007**: Le protocole MUST inclure un numéro de séquence, un CRC16 et un
  accusé de réception ; les commandes non idempotentes (clics, frappes) MUST
  être dédupliquées par séquence.
- **FR-008**: Le backend MUST mesurer la latence de bout en bout et exposer
  p50/p95/p99, le taux de NACK/CRC et l'état du périphérique aux métriques
  existantes.
- **FR-009**: Un backend unhealthy MUST bloquer les actions via la porte
  existante (`SanityChecker`/JIT) et non par une exception non gérée.
- **FR-010**: L'identité USB du périphérique (VID/PID, descripteurs, nom)
  MUST être configurable et documentée, pour correspondre au matériel réel
  utilisé.
- **FR-011**: Le mode ghost `SendMessage` MUST rester désactivé par défaut et
  MUST être documenté comme palier 0, non représentatif d'un périphérique.
- **FR-012**: Les tests MUST couvrir un simulateur de firmware sans matériel,
  et un test matériel (marqueur `hil`) séparé de la CI par défaut.
- **FR-013**: Le firmware MUST offrir les trois transports (série USB, HID
  brut, réseau) sans reflash ; le transport actif MUST être sélectionnable au
  boot ou par commande, afin que le passage d'une topologie à l'autre
  (même hôte / VM / distante) ne demande pas de reprogrammer la carte.

### Key Entities

- **InputBackend**: implémentation d'un palier ; état `healthy`/`degraded`/
  `unavailable`, métriques de latence, capacité de batch.
- **HidFrame**: unité de transport (magic, version, type, séquence, longueur,
  payload, CRC16).
- **HidMacro**: suite de pas `(dt_ms, type, params)` rejouée par le firmware.
- **Keymap**: table caractère → `(usage HID, modificateurs)` pour un layout
  cible donné.
- **Calibration**: transformation entre coordonnées client/écran et plage HID,
  avec date, écran, résolution et source de vérification.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100 % des clics du scénario de validation atteignent la cible à
  ±2 px après calibration, sur 1 000 clics.
- **SC-002**: 0 touche ou bouton resté enfoncé sur 10 000 événements, y compris
  avec coupure du lien et arrêt d'urgence.
- **SC-003**: Latence commande → report USB p95 ≤ 10 ms en local, ≤ 25 ms en
  réseau ; cadence de macro p95 à ±2 ms.
- **SC-004**: Aucun fallback silencieux : 100 % des backends indisponibles
  produisent une erreur de boot ou un blocage d'action explicite.
- **SC-005**: Le simulateur de firmware permet d'exécuter toute la suite de
  tests d'entrée sans matériel, en < 30 s.

## Assumptions

- La cible est Windows (le runtime actuel l'est) ; les paliers 0–3 sont
  spécifiques à Windows, le palier 4 est agnostique.
- La carte est une seule RP2040 flashée une fois, capable des trois transports ;
  la topologie se choisit par configuration, pas par reflash.
- Le client de poker accepte un périphérique HID standard ; aucun pilote
  propriétaire n'est requis côté cible.
- L'opérateur peut connecter un périphérique USB ou réseau à la machine cible,
  directement ou via un KVM.
- La capture d'écran reste sur le chemin actuel (WGC) pour les topologies
  locale et VM ; la topologie KVM externe est une option distincte.
- Le layout clavier de la cible est connu et stable pendant la session.

## Décisions ouvertes (bloquantes)

| Id | Décision | Résolution | Impact |
|---|---|---|---|
| D1 | Topologie | **tranchée 2026-12-02 : les trois**, au choix selon le moment | transport configurable au boot, jamais figé ; calibration absolue **et** asservie |
| D2 | Matériel | **tranchée 2026-12-02 : RP2040 + TinyUSB** | firmware C maison, HID brut sans pilote |
| D3 | Palier noyau | **tranchée 2026-12-02 : Interception inclus**, transitoire | installation/désinstallation du pilote, revue à chaque mise à jour Windows |
| D4 | Conformité | **ouverte** : cadrage fidélité d'entrée, ou amendement de la constitution §VII | périmètre documentaire |

D4 est un préalable : la constitution §VII interdit les mécanismes d'évasion de
détection. Le plan technique ci-joint décrit la **fidélité du flux d'entrée**
(compatibilité Raw Input/DirectInput, topologie distante, latence, fiabilité) ;
toute formulation ou fonctionnalité orientée non-détection exige une décision
écrite et une révision de la constitution avant implémentation.

## Hors périmètre

- La dissimulation du processus, du pilote, de la VM ou de la capture.
- Le contournement d'un anti-cheat ou d'une protection de plateforme.
- La stratégie poker, la vision et la décision (inchangées).
- Le mode ghost `SendMessage` (conservé tel quel, désactivé par défaut).
- Le choix définitif du matériel, tant que D1–D4 ne sont pas tranchées.
