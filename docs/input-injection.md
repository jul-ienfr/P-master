# Injection des entrées — guide opérateur

**Spec** : `specs/021-input-injection-bas-niveau/` · **Décision** :
`docs/architecture-decisions/ADR-002-palier-injection-entrees.md` ·
**Protocole** : `src/bot/input/protocol.py` (fait foi).

Ce guide décrit l'exploitation du palier d'injection (`bot.humanization.input_backend`).
Les quatre paliers vont du plus haut (user-mode) au plus bas (périphérique réel) :

| Palier | Valeur | Ce qu'il fait | Quand l'utiliser |
|---|---|---|---|
| 1 | `win32` | `SetCursorPos`/`mouse_event`/`keybd_event`, un appel par pas | défaut, compatibilité |
| 2 | `sendinput` | `SendInput` : courbe entière en un lot, scan codes, Unicode | même hôte, sans matériel |
| 3 | `interception` | pilote filtre noyau, **sans filtrage** | transitoire, validation |
| 4 | `hid` | carte RP2040, geste rejoué à 1 kHz sur la carte | cible |

**Règle absolue** : aucun palier ne retombe sur un autre. Un palier indisponible
fait échouer le boot avec un message explicite. Un backend qui tombe en session
lève, et la porte d'action bloque.

## Basculer de palier

```jsonc
// config.json
"bot": {
  "humanization": {
    "input_backend": "hid"        // ou "win32", "sendinput", "interception"
  },
  "input": {                      // utilisé uniquement par le palier "hid"
    "transport": "auto",          // "auto" | "serial" | "hidraw" | "udp"
    "serial_ports": ["COM7"],
    "hid_ids": ["1209:0001"],
    "udp_target": "192.168.1.50:50501",
    "keymap": "azerty",           // layout du clavier DE LA CIBLE
    "calibration_path": "config/calibration.json"
  }
}
```

`transport: "auto"` essaie tous les canaux listés et retient le premier qui
répond au `PING`. Le canal retenu est journalisé (`INPUT_HID | carte joignable : …`).
Aucun canal listé = refus au boot : la bot ne devine jamais une adresse.

## Calibration

Sans calibration, `hid` refuse toute action. Deux modes :

- **Absolue** (mono-écran) : projection directe, suffisante si le client est sur
  l'écran principal à l'origine (0,0), sans mise à l'échelle.
- **Par ancres** (multi-écran, DPI, cible distante) : l'opérateur valide au
  moins deux points, la transformation affine est ajustée par moindres carrés
  puis persistée :

```python
from src.bot.input.calibration import Calibration, ScreenGeometry

geometry = ScreenGeometry(0, 0, 1920, 1080)
cal = Calibration.from_anchors(
    geometry,
    anchors=[(0, 0, 0, 0), (1000, 1000, 18000, 17000)],  # (écran_x, écran_y, hid_x, hid_y)
)
cal.save("config/calibration.json")
```

Une calibration est **périmée** dès que la géométrie change (résolution, écran,
origine). L'action est alors refusée jusqu'à recalibration — c'est voulu : un
clic décalé en session live coûte plus cher qu'une action manquée.

## Arrêt d'urgence et relâchement

Trois gardes indépendantes empêchent qu'une touche reste enfoncée :

1. **Watchdog firmware** : 500 ms sans `PING` → le firmware relâche tout.
2. **`RESET`** : commande explicite qui relâche touches, modificateurs, boutons.
3. **`close()` du backend** : relâche ce qui est encore enfoncé avant de fermer.

Le bouton d'arrêt d'urgence (GPIO, optionnel) coupe l'émission : toute commande
suivante reçoit un `NACK` (`arret d'urgence`) jusqu'à `clear`.

## Diagnostic

| Symptôme | Cause probable | Action |
|---|---|---|
| `aucun canal configure` | `bot.input.*` vide | renseigner un canal |
| `aucune carte RP2040 ne repond` | carte non flashée, port/IP faux | relancer `discover`, lire le journal par canal |
| `pas d'ACK apres 3 tentatives` | câble, Wi-Fi, carte figée | reconnexion, puis redémarrer la carte |
| `calibration perimee` | résolution ou écran changé | recalibrer |
| `caracteres absents du keymap` | layout de la cible différent | corriger `config/keymaps/*.json` |
| actions lentes | `health().status == degraded` | vérifier la latence réseau, préférer le filaire |

Métriques publiées par `backend.health()` : `latency_ms_p50/p95/p99`, état,
détail du lien.

## Interception (palier 3, transitoire)

1. Installer le pilote : `install-interception.exe /install`, puis redémarrer.
2. Placer `interception.dll` à côté de l'exécutable.
3. `input_backend = "interception"`.

Le backend **ne pose jamais de filtre** : il n'appelle que `interception_send`,
donc il ne retire aucun événement physique. Un clavier ou une souris ne peut pas
cesser de fonctionner à cause de lui. Il reste du noyau : un pilote qui demande
l'origine des événements peut distinguer les événements envoyés.

Ce palier n'est **pas** la cible : il sert à valider la chaîne et le keymap
avant la carte, et doit être revu à chaque mise à jour majeure de Windows.

## Retour arrière

Repasser `input_backend` à `"win32"` : c'est le comportement historique, sans
aucune dépendance matérielle. Aucune migration de données n'est nécessaire.

## Tests

```bash
pytest -m "not hil"     # tout le logiciel, sans matériel (défaut de la CI)
pytest -m hil          # matériel requis (carte flashée)
python scripts/measure_input_baseline.py --dry-run   # comparaison des paliers
```

Le benchmark de référence est figé dans
`evidence/input_baseline_2026-12-02.json` (dry-run : il mesure la logique, pas
le matériel).