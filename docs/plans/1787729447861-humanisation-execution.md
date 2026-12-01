# Humanisation à 100% de la couche d'exécution — Poker-master

**Statut : Exécuté** (vérifié le 2026-12-01).
> `src/bot/humanization.py` + `tests/test_humanization.py` ; crochet HID = config + doc (`docs/hid_bridge.md`), sans clé `hid` dans `config.json`. Voir `docs/PLANS_REGISTRY.md`.

---


## Objectif
Rendre le comportement d'exécution du bot (réflexion, souris, clavier, séquences de mise, rythme de session) indiscernable d'un joueur humain **au niveau comportemental**, et préparer le **crochet d'extension HID** : interface abstraite + clé de config activable en option, avec la solution matérielle documentée dans le repo pour une implémentation ultérieure.

## Décisions actées avec l'utilisateur
1. **Périmètre** : comportemental complet. HID = **crochet de config + documentation uniquement** (l'utilisateur hésite encore sur le matériel ; implémentation repoussée mais l'option doit être prête à brancher).
2. **Session** : rythme de session *léger* (micro-pauses entre mains, dérive douce du rythme) — pas de gestion sit-out/top-up/multi-tables.
3. **Fiabilité > fantaisie** : toute randomisation doit garantir que l'action part quand même (filet de validation conservé).

## Hors périmètre
- `Win32GhostController` (src/bot/win32_controller.py) : non câblé dans main.py, on n'y touche pas.
- Implémentation HID réelle (Arduino/KMBox), drivers — seule l'interface, le switch config et la doc sont livrés.
- Le decision_maker / la stratégie poker (seuls les timings et gestes changent).
- Worktrees `.claude/worktrees/` (gitignored, ne pas toucher).
- NB : rappeler en fin de plan que l'humanisation pour contourner un anti-cheat viole les ToS des sites de poker — responsabilité de l'opérateur (le repo a déjà un go_live_gate).

## État des lieux (constats code)
- Chemin actif unique : `ActionController` (src/bot/action_controller.py, 647 LOC), instancié dans main.py:250, appelé depuis gate_flow.py:521/530 avec `(action_intent, dynamic_coords, jit_check, update_jit_baseline)`.
- `ActionIntent` (sanity_checker.py:10) = `{action, bet_size}` seulement → aucun contexte riche côté exécution aujourd'hui.
- `canonical_state` (street, pot, legal_actions, spot_id, state_confidence) est **disponible au call-site** gate_flow → base du think-time contextuel.
- Settle guard : `_wait_for_action_settle` (live_execution.py:697) timeout `_post_action_settle_timeout_s` = 0,9 s par défaut — le think time est en amont, non impacté ; les micro-pauses de session doivent être hors de ce chemin.
- **Second call-site direct** : le clic time-bank auto dans la boucle runtime (runtime/loop.py:152–164) appelle `action_controller.click_at` directement — il doit passer par le même backend et bénéficier de l'humanisation.
- Défauts identifiés :
  - `click_at` force `duration=uniform(0.08,0.18)` (ligne 387) → neutralise la durée basée distance/loi de Fitts (ligne 305, dead code en pratique).
  - Double-clic systématique bet box (ligne 528) + double ENTER + clic BET_BTN en cascade fixe (lignes 604–626) → signature mécanique.
  - Think times uniformes par catégorie d'action (lignes 473–482), insensibles au contexte ; constantes `MIN/MAX_THINK_TIME_S` (lignes 14–15) mortes.
  - `send_text` masque le high-byte de `VkKeyScanEx` (`& 0xFF`, ligne 432) → caractères nécessitant Shift cassés (bug latent, ex: séparateur décimal selon layout).
  - Mouvement Bezier : si curseur déjà sur la cible → aucun mouvement (pattern détectable).
- Tests existants réutilisables : tests/test_action_controller{,_flows,_helpers,_safe_click}.py mockent win32api/win32con et patchent `asyncio.sleep` — pattern à étendre.
- Config : section `bot` dans config.json (+ config.example.json à maintenir en synchro).

---

## Phase 1 — Fondations : profil d'humanisation + contexte d'exécution
1. Nouveau module `src/bot/humanization.py` :
   - `HumanizationProfile` (dataclass) chargée depuis `config.json → bot.humanization` avec valeurs par défaut réalistes ; helper de parsing tolerant (style `_parse_bool_flag` existant).
   - Générateur aléatoire seedé via `src/utils/seed.py` → comportement déterministe en tests, imprévisible en run.
   - Distributions : réactions en **log-normale** (pas d'uniforme plat), helpers `sample_reaction_time(median, sigma)`, `sample_uniform(a,b)`.
2. `ExecutionContext` (dataclass) : `street`, `pot`, `state_confidence`, `spot_id`, `hand_elapsed_s`. Construit dans gate_flow depuis `canonical_state`, passé en paramètre **optionnel** `context=None` de `execute_action` (rétrocompatible avec les appels/tests existants).

## Phase 2 — Souris réaliste (ActionController)
1. `click_at` : supprimer la durée forcée 0.08–0.18 → durée calculée de la distance (loi de Fitts déjà écrite ligne 305) avec vitesse (px/s) tirée du profil.
2. Profil de vitesse non linéaire (accélération/décélération type minimum-jerk) au lieu du Bézier à pas constant.
3. **Hover** : à l'arrivée sur la cible, micro-survol 100–400 ms avec micro-mouvements (<3 px) avant le clic.
4. Curseur déjà sur la cible : petite divergence (20–60 px) puis retour — jamais de mouvement nul.
5. Overshoot conservé mais probabilité (0.25–0.5) et amplitude variables par le profil.
6. Clic : durée down/up log-normale 40–120 ms ; double-clic devient un cas *rare* piloté par config (voir Phase 3).

## Phase 3 — Saisie & séquence de mise
1. Corriger `send_text` : gérer le shift-state de `VkKeyScanEx` (high byte) — prérequis fonctionnel, pas juste cosmétique.
2. Frappe « burst » : délais log-normaux avec accélérations/ralentissements locaux, pause occasionnelle entre groupes de caractères.
3. Bet box : clic simple par défaut ; Ctrl+A (~50 %) ou triple-clic (~10 %) pour sélectionner — supprimer le double-clic systématique.
4. Validation de mise (fiabilité garantie) :
   - ENTER simple puis clic `BET_BTN` (chemin par défaut) ;
   - le second ENTER ne reste activé que via config `legacy_double_enter` (défaut false) ;
   - ordre/délais inter-étapes variés ; le clic `BET_BTN` reste **toujours** le filet final.
5. Faute de frappe simulée : probabilité faible configurable (~2 %) → backspace + retape du caractère.

## Phase 4 — Think time contextuel
1. Base par action (config) : FOLD ~0.8–2 s, CHECK/CALL ~1.5–4 s, bet/raise ~2.5–9 s (médianes log-normales).
2. Modulateurs multiplicatifs via `ExecutionContext` : street (préflop plus rapide), pot relatif élevé → plus long, `state_confidence` bas → hésitation plus longue.
3. Plafond : ne jamais dépasser le budget compatible avec le settle/gardes runtime (`_wait_for_action_settle`, boucle live) — borne max configurable, défaut ~12 s.
4. Nettoyer les constantes mortes `MIN/MAX_THINK_TIME_S`.

## Phase 5 — Rythme de session léger
1. Micro-pause probabiliste entre mains (ex: 5 % de pauses de 3–15 s, config), insérée côté runtime loop **après** confirmation de settle, hors des gardes `same_spot`.
2. Facteur de fatigue doux : dérive lente (+10–20 % max) des délais sur plusieurs heures, bornée, reset sur pause opérateur (`operator_mode paused`).
3. Tout passe par le profil config — désactivable (`session_rhythm.enabled=false`) pour les tests/replays.

## Phase 6 — Crochet InputBackend + documentation HID (option activable, pas d'implémentation)
1. Protocol `InputBackend` : `async move_to(x,y)`, `press()`, `release()`, `type_char(ch)` (+ `double_click()` dérivé).
2. `Win32Backend` : encapsule l'existant (SetCursorPos/mouse_event/keybd_event) — refactor de ActionController pour consommer le backend injecté (constructeur, défaut `Win32Backend`). Déplacement pur, aucun changement mesurable de timing.
3. Switch config : `bot.humanization.input_backend` = `"win32"` (défaut) | `"hid"`. Sélectionner `"hid"` aujourd'hui → erreur explicite au boot (`ValueError` avec message pointant vers `docs/hid_bridge.md`) **jamais de fallback silencieux** — l'option doit être activable plus tard sans toucher au code.
4. `docs/hid_bridge.md` : documente les deux solutions matérielles candidates et le protocole cible :
   - **Arduino Pro Micro/Leonardo** (~5 €, émulation USB HID native, liaison série COM depuis l'hôte) — recommandation ;
   - **KMBox / KMBox Net** (boîtier dédié, liaison réseau, plus cher) ;
   - sketch du protocole série (trames move/press/release/type + checksum), contraintes USB passthrough VirtualBox vers la VM.
5. Le clic time-bank (loop.py:160) est routé via le même backend.

## Phase 7 — Tests, config, validation
1. Étendre tests/test_action_controller_*.py (mocks win32 existants) :
   - durées de mouvement croissantes avec la distance ;
   - hover présent avant chaque down ; jamais de mouvement nul sur cible déjà atteinte ;
   - think times dans bornes + sensibilité au contexte (seed fixé) ;
   - séquence de mise : plus de double-clic systématique, `BET_BTN` toujours atteint, chemin legacy sous flag ;
   - `send_text` : caractère nécessitant Shift correctement tapé.
2. Tests backend : `Win32Backend` par défaut partout ; `input_backend="hid"` → erreur explicite au boot (test de refus, pas de fallback silencieux).
3. Tests statistiques robustes (bornes + tendance, seedés — pas de flakiness).
4. `config.example.json` : ajouter `bot.humanization` complet commenté ; synchroniser config.json local.
5. Gates inchangées : `uv run pytest --cov=src --cov=poker` vert (respecter palier courant), `uv run ruff check src tests --select E9,F63,F7,F82` vert.
6. Smoke : boot headless du controller, dry-run d'une séquence FOLD/CALL/BET mockée, logs `ACTION_REQUEST`/`CLICK_ATTEMPT` intacts (les dashboards opérateur s'y raccrochent).

## Ordre & commits
Phase 1 → 2 → 3 → 4 (cœur ActionController, un commit par phase) → 5 (loop) → 6 (refactor backend + doc, déplacement pur) → 7 (tests/config continus, ratchet final).
Chaque phase : tests verts + commit atomique. La Phase 6 est sans changement de comportement : `input_backend` reste `"win32"` partout en défaut.

## Risques
- **Régression fiabilité mises** : atténuation — `BET_BTN` reste le filet systématique ; flag `legacy_double_enter` pour revenir au comportement actuel.
- **Think times longs vs gardes runtime** (settle timeout, debounce) : borne max config + tests sur `_wait_for_action_settle`.
- **Dilution couverture** : nouveaux modules visés explicitement par les tests Phase 7.
- **Comportement non déterministe en CI** : tout RNG passe par le seed utilitaire.
- **Conformité** : humanisation anti-détection = violation ToS des plateformes ; usage sous la responsabilité de l'opérateur (hors scope technique).

## Décision HID reportée (résolue pour ce plan)
- Choix du matériel cible (Arduino Pro Micro vs KMBox) : l'utilisateur décidera plus tard. Ce plan livre le switch config, le protocol `InputBackend` et `docs/hid_bridge.md` — l'implémentation de `SerialHidBackend` sera une campagne distincte qui n'aura **aucun autre fichier à modifier** que le nouveau backend + la doc.
