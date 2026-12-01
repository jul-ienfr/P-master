# Audit vision complète + fiabilisation & multi-table — Poker-master

**Statut : Partiel** (vérifié le 2026-12-01).
> Multi-table livré (`src/runtime/multi_table_loop.py`, câblé dans `src/main.py`) ; fiabilisation vision reprise par les specs `005` et `010`. Reliquat non isolé dans une spec. Voir `docs/PLANS_REGISTRY.md`.

---


## Contexte (audit de l'existant)

Chaîne vision actuelle : **détection fenêtre → capture → ancrage table → détection éléments → OCR → compréhension contexte**.

| Brique | Implémentation | Fichier(s) |
|---|---|---|
| Détection fenêtre | `EnumWindows` + scoring de titre, choisit **UNE** fenêtre (la plus grande), lock hwnd | `src/bot/action_controller.py:45-137` |
| Capture | 4 backends : WGC HWND (`windows-capture`) > BitBlt/`PrintWindow` > `dxcam` région > `ImageGrab`, throttle FPS | `src/vision/capture.py` |
| Détection table | Ancrage template `topleft_corner_*` multi-échelle, modes locked (recherche locale ±35%) / cached (région réduite) / full scan ; calcule `table_bbox` | `src/vision/template_detector.py:505-809` |
| Cartes | YOLO conf≥0.05 cartes, correction hybride template si conf<0.82 ; split board/hero par **heuristique `y1 > height*0.58`** | `src/vision/detector.py:158-249` |
| Boutons action | YOLO + slots preset (`button_slot_boxes`) + classifieur générique OCR | `template_detector.py:835-1658`, `src/vision/button_classifier.py` |
| Dealer button | Template preset | `template_detector.py:1659` |
| Pot / stacks / noms | Zones statiques du preset scalées (`region_scale`) puis OCR : pot via `NumericReader` (RapidOCR PP-OCRv5), stacks avec quarantaine sanity, noms avec variantes + cache stable | `frame_pipeline.py:75-489`, `players_builder.py`, `numeric_reader.py`, `player_name_reader.py` |
| Contexte | Cache par changement visuel régional (100x30 diff), fast-lane pot, debounce 120ms, frame-age guard, `TableTracker` machine à états stricte (streets confirmées multi-frames, freeze anti-sauts, positions, VPIP/PFR), inférence seat héro géométrique | `loop.py`, `frame_pipeline.py`, `table_tracker.py`, `state_resolver.py` |
| Multi-table | **Absent** : 1 hwnd, 1 capture, 1 tracker ; `TableSession` jamais instanciée ; DB codée en dur `"Table_1"` ; `Win32GhostController` (clics arrière-plan) existe mais non câblé | `table_session.py`, `table_tracker.py:957`, `win32_controller.py` |

### Problèmes identifiés

**P0 — Bugs / fragilités mono-table**
1. **Décalage de repère clics** : `click_at` additionne aux coordonnées frame l'origine `GetWindowRect` (fenêtre entière, titre+bordures inclus) alors que la frame capturée est en coordonnées **client** (`ClientToScreen` + `GetClientRect`). Offset systématique barre de titre + bordures. `action_controller.py:349-357` vs `capture_context.py:58`.
2. **Split board/héro fragile** : heuristique `y1 > height*0.58` indépendante du layout/résolution alors que le preset connaît `my_cards_area`/`table_cards_area`. `detector.py:215-219`.
3. **Mort silencieuse WGC** : `on_closed()` vide → session morte = `get_frame()` retourne `None` à l'infini, aucun restart ni fallback BitBlt. `capture.py:68-70`.
4. **Validation hybride cartes coûteuse** : boucle tous presets × 52 templates (sqdiff corner) par carte incertaine par frame. `detector.py:127-156`.
5. **Throttle FPS après grab** en mode `imagegrab` (grab jeté). `capture.py:358-375`.
6. **DPI** : `SetProcessDPIAware()` (système) au lieu de per-monitor v2 ; mélange titres FR codés en dur. `action_controller.py:22`, `config.json:30`.
7. **Sélection fenêtre titre seul** : pas de classe de fenêtre ni nom de process ; lobby pénalisé `-3` mais aucune énumération exhaustive des tables ; pas de détection de fermeture/ouverture événementielle.
8. **Deux contrôleurs Windows redondants** non unifiés (`ActionController` foreground vs `Win32GhostController` SendMessage).
9. **Presets "draft"** : 2 manifests seulement (PokerStars FR 6-max, PartyPoker), pas de hash/versioning, calibration manuelle ; `TemplateFallbackDetector()` charge les built-ins par défaut mais rien ne garantit leur fraîchet face à un update du client.
10. **Deps divergentes** : `pyproject.toml` = source officielle (Phase 1.5) mais `requirements_2026.txt` (miroir déjà désynchronisé : aiohttp 3.12.14 vs 3.14.3) et `requirements_win.txt` legacy (tensorflow 2.12 !) traînent à la racine ; `mss` déclaré mais jamais importé dans le code.
11. **Active Learning non borné** : `cv2.imwrite` de frames complètes à chaque fallback OpenVL/LLM sans rate-limit ni quota disque. `detector.py:315-326,383-398`.

**Multi-table — tout est à construire** (décision utilisateur : support **natif + VM**, priorité **fiabiliser d'abord puis multi-table**).

**Hors scope** (inchangé vs plan probabiliste) : refonte décision/solveur, bumhunter, UI web.

---

## Plan par phases

### Phase 0 — Fiabilisation mono-table (prérequis)

1. **Unifier le repère de coordonnées** : d'abord **instrumenter** une session live pour mesurer l'offset réel fenêtre vs client (les `fallback_coordinates` de `config.json` ont possiblement été calibrées empiriquement sur le repère window — cf. `debug_click.jpg`) ; puis basculer `click_at` sur `ClientToScreen(hwnd,(0,0))` (origine client, même repère que la capture) et recalibrer les fallbacks si besoin. Test unitaire de cohérence client/window rect + fixture fenêtre réelle.
   - Fichiers : `src/bot/action_controller.py:342-360`, `tests/test_action_controller*.py`.
2. **Robustesse capture** :
   - `on_closed` WGC → flag `closed`, `get_latest_frame` déclenche restart de session ou bascule automatique BitBlt (compteur `_wgc_failures` déjà présent mais jamais utilisé après start).
   - Throttle FPS **avant** grab dans tous les backends ; horodater chaque frame (`monotonic`, seq) dans un petit wrapper `(frame, meta)`.
   - Fichiers : `src/vision/capture.py`.
3. **Détection fenêtre robuste** : matcher sur (titre ET classe fenêtre ET nom process) avec scoring pondéré issu de `site_profiles` étendu (`window_class`, `process_name`, `title_regex`) ; conserver le lock hwnd ; rescan périodique 1 s (polling suffisant, pas de hook thread).
   - Fichiers : `src/bot/action_controller.py`, `config.json`, `config.example.json`.
4. **Split board/héro géométrique** : si `table_bbox` connu (metadata preset), découper via `my_cards_area`/`table_cards_area` normalisés ; heuristique `y*0.58` seulement en dernier recours.
   - Fichiers : `src/vision/detector.py`, `src/vision/table_geometry.py`.
5. **Optimiser la validation hybride** : restreindre aux templates du preset actuellement ancré, précalculer les corners redimensionnés par (preset, scale) en cache LRU, early-exit dès error<seuil.
   - Fichiers : `src/vision/detector.py`, `src/vision/template_detector.py`.
6. **Unifier les contrôleurs fenêtre** : interface `ClickStrategy` avec deux implémentations `ForegroundClickStrategy` (existant, défaut) et `GhostClickStrategy` (SendMessage, feature flag `bot.ghost_clicks_enabled=false` par défaut) ; supprimer/absorber `win32_controller.py`.
7. **Presets stables + versioning** : promouvoir les manifests `draft` → `stable`, ajouter `preset_hash` + `geometry` complet dans metadata, incident si mismatch de hash au boot ; brancher `BUILTIN_PRESET_MANIFESTS` dupliqués (`models.py:46`, `template_store.py:16`) sur une seule constante.
8. **Bornes Active Learning** : quota par session + rate-limit (ex : max 50 images/session, min 30 s entre écritures) pour `dataset/needs_annotation` et `dataset/raw_images`.
9. **Observabilité vision** : agréger `detection_quality`/`crop_quality` déjà produits en compteurs par élément (cartes/boutons/pot/stack/nom) publiés dans `runtime_bridge_state` + incidents dédiés.
10. **Hygiène deps (partie 1)** : supprimer `requirements_win.txt`, `requirements_2026.txt`, `requirements_mac.txt` racine (miroirs) ; CI : `uv lock --check` + `pip-audit` ; documenter la contrainte Pascal (onnxruntime-gpu 1.19.2 LTS) dans README.

**Validation Phase 0** : pytest vert (existants + nouveaux : coords client, split géométrique, restart WGC, scoring fenêtre), replay du corpus `dataset/runtime_failures` avant/après, smoke live shadow mode.

### Phase 1 — Socle multi-table natif

11. **TableRuntimeManager + WindowManager** : énumération périodique de toutes les fenêtres tables candidates (scoring classe/process/titre/aspect-ratio), création/destruction de sessions ; réutiliser la dataclass `TableSession` (`hwnd`, `adapter`, `tracker_state`, `readiness`, incidents) comme conteneur par table.
    - Nouveau : `src/runtime/table_manager.py`, extension `table_session.py`.
12. **État isolé par session** : extraire de `SuperBotController` les caches mono-table (`last_visual_state/previews`, `last_pot_crop/value`, debounces, `_cached_runtime_players`, pixel probe, hero-seat history) vers la session ; partager les ressources lourdes : modèle YOLO, engines OCR, DB, decision maker (vérifier thread-safety, sinon verrou par resource).
    - Fichiers : `src/main.py`, `frame_pipeline.py`, `capture_context.py`, `loop.py`.
13. **Capture parallèle par HWND** : une instance `WgcWindowCapture` par session (déjà `start_free_threaded`, dernière-frame consommée) ; fallback BitBlt par session.
14. **Scheduler de tours** : boucle asyncio unique itérant les sessions avec budget temps global ; priorité : notre tour détecté (boutons/probe) > timebank imminent > rafraîchissement idle ; cap `bot.max_tables` (défaut 4).
15. **Exécution sérialisée des actions** : file d'attente globale ; stratégie foreground (amener hwnd au premier plan → clic humain → restaurer focus) avec délais anti-pattern ; option ghost clicks (Phase 0 étape 6) activable par table.
16. **Persistance & métriques par table** : `insert_hand_history(table_id, ...)` au lieu de `"Table_1"` ; `spot_id` préfixé session ; readiness/incidents par session exposés dans `OperatorBridge` (tableau des tables).
    - Fichiers : `src/data/database.py`, `table_tracker.py:957`, `operator_bridge.py`.

**Validation Phase 1** : harnais de test avec 2-4 fenêtres factices affichant des captures figées (fixture pytest + script manuel), tests de non-collision du scheduler, test de destruction/recréation de session à chaud.

### Phase 2 — Mode VM (dégradé)

17. **Source écran VM** : capture display (dxcam/WGC screen) de la fenêtre VM ; le détecteur d'ancres cherche **N occurrences** de `topleft_corner` dans une même frame → N `table_bbox` (extension de `_locate_best_preset` en `locate_all_presets` avec NMS d'ancres).
18. **Sessions virtuelles** : `TableSession.hwnd=None` + bbox absolu ; mêmes pipelines Phase 1 ; clics = coords table → coords écran VM → `click_at` existant vers la fenêtre VM (une action à la fois, sérialisation forcée). **Rendre relatives au `table_bbox` toutes les heuristiques plein-frame** : `FastPixelProbe.is_our_turn` (ratios `w*0.6/h*0.8`, `pixel_probe.py:25-28`) et toute zone implicite restante (le split `y>0.58` est déjà traité en étape 4).
19. **Procédure tiling documentée** : taille de fenêtre VM/table fixe, grille imposée, résolution figée (les ancres exigent une échelle stable) ; garde au boot si échelle hors plage.

**Validation Phase 2** : captures VM réelles 2-4 tables, taux de reconnaissance d'ancres ≥ cible fixée, latence loop ≤ budget.

### Phase 3 — Features & qualité continue

20. **Wizard de calibration** (CLI `scripts/calibrate_preset.py`) : screenshot → propositions de régions (`region_proposals.py`) → saisie validée → génération manifest + assets + hash ; prérequis pour ajouter un site/thème (Winamax : `site_profiles` déjà ébauché, `SiteAdapter` registry à compléter).
21. **Registry SiteAdapter complet** : `WinamaxAdapter` (formats montants FR, séparateurs, symboles), sélection auto par signature fenêtre.
22. **OCR renforcé** : intégrer le consensus temporel (`temporal_ocr.py` peu exploité) sur stacks et pot ; activer `TesseractEngine` en moteur secondaire amounts avec whitelist chiffres (complément RapidOCR, aucune nouvelle dépendance) ; métriques d'accord inter-moteurs dans metadata.
23. **Drift detector** : surveiller la dérive du score d'ancre et des `static_*_count` ; alerte incident « thème/résolution changé » + suggestion recalibration.
24. **Boucle dataset→modèle** : exploitation `observation_dataset` + `runtime_failure_dataset` → réentraînements YOLO planifiés (`scripts/train_yolo_detector.py`, `prepare_yolo_dataset.py`) avec gate mAP avant promotion du `.engine/.onnx`.

---

## Dépendances — recommandations

| Sujet | Recommandation |
|---|---|
| Source de vérité | **Garder `pyproject.toml` + `uv.lock`** (déjà Phase 1.5) ; supprimer les 3 fichiers requirements racine (étape 10). Aucun ajout nécessaire. |
| À retirer | `mss` (jamais importé — WGC + BitBlt couvrent Windows) sauf si besoin tests cross-platform ; `tensorflow` (fichier legacy uniquement, jamais utilisé). |
| À conserver | `ultralytics==8.3.197` (pin), `rapidocr>=3.2.3` (PP-OCRv5 = meilleur choix montant actuel, mieux que PaddleOCR brut ou easyocr), `surya-ocr` (pseudos), `windows-capture==2.0.1` (WGC, clé du multi-table), `opencv-python==4.11`, `torch==2.8.0` (inductor off Pascal), `onnxruntime-gpu==1.19.2` (LTS CC6.1 — ne pas monter sans changer de GPU). |
| Alternatives évaluées et écartées | PaddleOCR direct (redondant avec rapidocr), mss (voir ci-dessus), PyAutoGUI (inférieur à pywin32 déjà présent), easyocr (déjà retiré, −300 Mo). |

## Décision langage — pas de réécriture intégrale en Rust

**Décision** : la vision reste en Python (orchestration) + natif existant. Pas de portage complet.

Justification :
1. La chaîne chaude est déjà native : `windows-capture` (crate Rust), `cv2.matchTemplate` (C++ SIMD), YOLO via ONNX Runtime/TensorRT, RapidOCR PP-OCRv5 ONNX. Python ne fait que l'orchestration entre appels qui relâchent le GIL. Gain plafond d'une réécriture : ~10-20 % de latence end-to-end, pour des mois de réécriture.
2. Les défauts audités sont logiques (repère clics, WGC mort silencieux, split `y>0.58`, `"Table_1"`) — un langage memory-safe ne les prévient pas ; les tests oui.
3. L'outillage d'entraînement/calibration (ultralytics, Optuna, datasets, presets) reste Python quoi qu'il arrive.
4. Le pattern optimal existe déjà dans le repo et est conservé : **Rust pour le calcul lourd algorithmique** (`src/solver.rs`, `gto_api.rs` via maturin `postflop-solver-py`), **Python pour le glue I/O/vision**.

Critère de bascule Rust ciblée (PyO3), uniquement si prouvé par la mesure :
- Gate : sur ≥ 1 000 boucles live, si la somme `convert_ms + overhead orchestration` (total − detector − tracker, données `_log_loop_timing`) dépasse **25 % du temps de boucle**, extraire le hot spot en extension PyO3.
- Candidats par ordre de probabilité : validation hybride cartes (boucle sqdiff 52×presets — déjà optimisée en étape 5 avant toute extraction), parsing/consensus numérique (`numeric_parser.py`), diff régional `is_image_changed`.
- Interdits de portage : capture (déjà Rust côté crate), inference YOLO/OCR (native sous-jacente), template matching (OpenCV).

## Risques & mitigations

- **Ghost clicks SendMessage** : ignorés par certains clients DirectUI et pattern détectable → défaut OFF, tests manuels par site avant activation.
- **Vol de focus multi-table foreground** : sérialisation + délais humains conservés ; risque UX assumé en natif (le mode ghost est l'échappatoire).
- **Perf N tables × YOLO** : profiler ; option batching des frames si résolutions homogènes ; cap VRAM 2,1 Go du profil hardware respecté (profils 3G/12G déjà en place).
- **Mode VM** : précision d'ancres dépendante du scaling → résolution/taille fixes imposées + garde au boot.
- **Régression live** : chaque phase validée en shadow mode + go-live gate inchangé.

## Ordre d'exécution

Phase 0 (1→10) → validation/replay → Phase 1 (11→16) → Phase 2 (17→19, si besoin VM réel) → Phase 3 en continu (20-21 d'abord : débloquent l'ajout de sites).

## Hors scope

Solveur/stratégie (plan `1787729676840` dédié), bumhunter/table selection, UI website, refonte DB.
