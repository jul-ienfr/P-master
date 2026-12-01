# Feature Specification: Test end-to-end sur rejeu — capture → état → décision → action

**Feature Branch**: `014-end-to-end-replay`

**Created**: 2026-11-20

**Status**: Livrée (20/11/2026) — statut corrigé le 2026-12-01 (spec `015`) : 10 tests verts en 32,3 s, 4 scénarios + `suite.json`, commit `f1197c3` **non poussé** à la date du document. Reste ouvert : pousser le commit et confirmer la CI distante.

**Input**: Audit du 17/11/2026 — §3.4 (« Aucun test end-to-end « capture → action » sur un rejeu complet n'est évident dans la CI »), §6.3 (« Il manque un test end-to-end « capture → état → décision → action » et un test de non-régression de performance en CI »), Sprint 4 (« Tests end-to-end sur rejeux ») ; constitution §VI (« test d'intégration sur un état réel rejoué »).

## Contexte

L'audit relève trois fois le même manque : la CI couvre chaque maillon de la chaîne de décision, mais **aucun test ne relie la chaîne entière**. Le constat est vérifié, pas supposé — recherche du 20/11/2026 :

- `tests/test_frame_pipeline.py` couvre *frame → état* (`_process_frame`, métadonnées de qualité, régions) et s'arrête à l'état canonique ;
- `tests/test_main_decision_gate_replay.py` couvre *état → décision → action* (`_run_decision_gate_flow` avec `FixtureDecisionMaker` et `FixtureActionController`) mais **démarre à la fixture d'état canonique** ;
- les tests de boucle (`tests/test_runtime_loop*.py`) stubbent `_process_frame`, `_convert_state_for_tracker` et `_run_decision_gate_flow` — chaque couture est simulée, donc aucune n'est exercée en contexte ;
- aucun fichier de test ne contient à la fois un appel à `process_frame` **et** à `execute_action` (vérifié : seul `test_main_decision_gate_replay.py` a les deux, mais `process_frame` n'y est jamais appelé dans le flux de décision — ce sont deux tests séparés).

**Pourquoi c'est un vrai trou, et pas une redondance.** Chaque maillon est testé avec des entrées fabriquées à la main. Un défaut de *raccord* — une clé de métadonnée renommée entre la vision et le résolveur d'état, un board qui sort de la vision dans un format que `_convert_state_for_tracker` ne reconnaît plus, une action légale produite par la vision que le gate refuse ensuite — n'apparaît dans **aucun** test actuel. Le format de la couture n'est vérifié nulle part de bout en bout. C'est exactement la classe de défaut des constats F-01 (range héros) et F-12 (clé de cache du schedule) : des maillons corrects qui ne se parlent pas.

**Ce que « rejeu complet » signifie ici.** Le corpus est un jeu de frames versionné qui traverse la chaîne de production réelle :

1. **capture** : une frame (image) du corpus est fournie à `RuntimeLoop` via un `camera` de test — la boucle réelle, pas un stub de boucle ;
2. **état** : la frame passe par `FramePipeline._process_frame` réel (détecteur stubbé au niveau de l'image, comme les tests de vision existants) puis `_convert_state_for_tracker` réel ;
3. **décision** : l'état canonique traverse `_build_resolved_runtime_state`, `_build_gate_tracker_snapshot`, `_resolve_live_decision_context` et `_run_decision_gate_flow` réels — seule la **source** de décision (solveur) est un double, car aucun test ne peut exiger un solveur natif non déterministe en CI (constitution §VI : « aucun test ne dépend d'un modèle non déterministe sans double de test ») ;
4. **action** : l'exécution passe par `ActionController.execute_action` avec un **backend d'entrée de test** injecté (`InputBackend` est le crochet d'extension prévu pour cela, `action_controller.py:86`), de sorte que le clic est observé, jamais émis sur le bureau réel.

**Hors périmètre, dit explicitement :** l'OCR réel et l'inférence YOLO réelle (stubbés au niveau image, comme tous les tests de vision existants — les captures réelles ne sont pas committées, cf. F-08) ; le solveur natif réel (double de test) ; la conformité d'écran par site (F-08).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Un rejeu traverse la chaîne entière (Priority: P1)

En tant que mainteneur, je veux qu'un test rejoue une frame jusqu'à l'action exécutée en traversant la boucle de production réelle, afin qu'un défaut de raccord entre deux maillons soit attrapé par la CI.

**Why this priority**: c'est le manque nommé trois fois par l'audit (§3.4, §6.3, Sprint 4) et la classe de défaut qui a produit F-01 et F-12.

**Independent Test**: un test construit la boucle réelle avec un corpus de frames, l'exécute jusqu'à l'action, et vérifie que l'action exécutée correspond à la décision — chaque maillon traversé étant le maillon de production.

**Acceptance Scenarios**:

1. **Given** une frame de rejeu montrant un spot actionnable (cartes héros, board, boutons), **When** la boucle réelle l'ingère, **Then** une décision est produite et l'action correspondante est exécutée via le backend d'entrée de test — sans exception, sans fallback silencieux.
2. **Given** le même rejeu exécuté deux fois, **When** les deux exécutions comparent leurs résultats, **Then** les décisions et actions sont identiques (déterminisme du chemin, constitution §« Déterminisme »).
3. **Given** une frame de rejeu non actionnable (pas de cartes héros, ou pas de boutons), **When** la boucle l'ingère, **Then** aucune action n'est exécutée et l'état est tracé comme non actionnable.

---

### User Story 2 - Le raccord des formats est vérifié de bout en bout (Priority: P1)

En tant que mainteneur, je veux qu'un test vérifie que les données produites par un maillon sont consommables par le suivant, afin qu'un renommage de clé ou un changement de format casse la CI au lieu de casser la production.

**Why this priority**: c'est le mécanisme exact par lequel les maillons corrects cessent de se parler (F-01, F-12) ; un test qui ne vérifie que « ça ne lève pas » ne l'attrape pas.

**Independent Test**: le test lit, à chaque couture, la valeur transmise par le maillon amont et vérifie qu'elle est celle consommée par le maillon aval (mêmes cartes, même board, même pot, mêmes actions légales) — pas seulement que le flux aboutit.

**Acceptance Scenarios**:

1. **Given** le rejeu, **When** l'état canonique est converti depuis l'état vision, **Then** les cartes héros, le board, le pot et les actions légales de l'état canonique correspondent à ceux de l'état vision (le test échoue si une carte ou une action est perdue en route).
2. **Given** le rejeu, **When** la décision est prise, **Then** la requête reçue par la source de décision porte les mêmes cartes héros, board, pot et actions légales que l'état canonique résolu — le test échoue si un champ est vide, renommé ou transformé en silence.
3. **Given** le rejeu, **When** le gate évalue l'action, **Then** l'action décidée figure bien dans les actions légales de l'état — un désaccord entre décision et légalité est un échec nommé.

---

### User Story 3 - Un rejeu dégradé est tracé, jamais silencieux (Priority: P2)

En tant que mainteneur, je veux qu'un rejeu dont un maillon se dégrade (confiance de vision basse, décision en fallback) produise une trace explicite, afin que la CI verrouille la règle « aucun repli silencieux » (constitution §IV) sur la chaîne entière.

**Why this priority**: la règle existe maillon par maillon ; la chaîne entière ne la vérifie pas.

**Independent Test**: un rejeu dont le double de décision retourne un fallback produit une entrée de journal avec la raison, et l'action exécutée est l'action fail-closed attendue.

**Acceptance Scenarios**:

1. **Given** une décision en fallback (source de décision indisponible), **When** la boucle l'exécute, **Then** l'action exécutée est l'action légale la moins engageante et le résumé de décision porte `fallback_used=true` avec une raison non vide.
2. **Given** une confiance de vision sous le seuil, **When** la boucle évalue le gate, **Then** le verdict du gate est explicite (bloqué ou assisté), jamais une exécution muette.

---

### Edge Cases

- **Frame sans détection** (image vide ou bruit) : la boucle ne produit ni décision ni action, ne lève pas, et trace l'état non actionnable — c'est le cas « caméra en veille ».
- **Spot actionnable mais contexte de décision indisponible** (pas de villain ou stack effectif nul) : la boucle trace `decision_context_unavailable` et n'exécute rien (branche existante de `loop.py`).
- **Frame périmée** (`frame_age_s` au-delà de `_max_live_frame_age_s`) : la boucle marque `stale_frame` et n'exécute pas d'action sur un spot périmé (garde existante).
- **Clic refusé par le backend de test** : le flux rapporte l'échec de clic au lieu de prétendre avoir exécuté (comportement déjà verrouillé par `test_run_decision_gate_flow_reports_click_failure_instead_of_fake_executed` — le rejeu end-to-end doit hériter de cette honnêteté).
- **Rejeu multi-cycles** : plusieurs frames enchaînées (nouvelle main, changement de rue) dans un même test, pour que la chaîne soit vérifiée en transition et pas seulement à froid.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001** : Un corpus de rejeu versionné (`tests/fixtures/end_to_end_replay_*.json`) décrit au minimum : une frame actionnable (image ou générateur déterministe + détection associée), l'état attendu à chaque couture, la décision attendue et l'action attendue.
- **FR-002** : Un test exécute la **boucle de production réelle** (`RuntimeLoop.run`) avec un `camera` de test qui sert les frames du corpus — la boucle, l'orchestration et le gate flow ne sont pas stubbés.
- **FR-003** : La chaîne vision est exercée au niveau de production (`FramePipeline._process_frame` réel, `_convert_state_for_tracker` réel) ; le détecteur et l'OCR sont des doubles injectés au niveau image (même motif que `tests/test_frame_pipeline.py`), jamais des stubs de la fonction qui les appelle.
- **FR-004** : La décision est prise par `DecisionMaker` réel avec un **solveur double** (`solve_spot_v2` déterministe) ; le test ne dépend d'aucun service externe ni du solveur natif (constitution §VI).
- **FR-005** : L'action est exécutée par `ActionController.execute_action` réel avec un **backend d'entrée de test** (`InputBackend`) qui enregistre les clics sans toucher au bureau ; le test vérifie l'action et les coordonnées observées.
- **FR-006** : Le test vérifie le **raccord des formats** à chaque couture (US2) : cartes héros, board, pot, actions légales — identiques de la vision jusqu'à la requête de décision, et cohérence décision/actions légales au gate.
- **FR-007** : Le test vérifie le **déterminisme** du chemin : deux exécutions du même corpus produisent les mêmes décisions et actions (US1 scénario 2).
- **FR-008** : Un rejeu non actionnable n'exécute aucune action et le trace explicitement (US1 scénario 3).
- **FR-009** : Un rejeu en fallback produit une trace explicite avec raison et une action fail-closed (US3).
- **FR-010** : Un rejeu multi-cycles (au moins deux mains ou deux rues) est couvert, pour vérifier la chaîne en transition (Edge Case 5).
- **FR-011** : Le test n'écrit **rien** hors de `tmp_path` : aucun clic réel, aucun fichier de log committé, aucune connexion réseau (constitution §VI).
- **FR-012** : Le test échoue avec un message **nommant la couture** en cause (par exemple « conversion vision → canonique : board perdu »), pas avec une assertion générique — un défaut de raccord doit être localisé par le message.

### Key Entities

- **Corpus de rejeu** : fichier JSON versionné décrivant frames, détections, décisions et actions attendues ; produit par un script daté, jamais à la main (constitution §VIII).
- **Backend d'entrée de test** : implémentation de `InputBackend` qui enregistre les appels (`move_to`, `press`, `release`, `type_char`) — le crochet d'injection prévu par le code de production (`action_controller.py:86`).
- **Couture** : chaque frontière entre deux maillons (vision→canonique, canonique→résolu, résolu→requête de décision, décision→gate, gate→exécution) où le format transmis est vérifié.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001** : un rejeu actionnable produit une action exécutée dont l'action et les coordonnées sont celles attendues, avec au moins cinq coutures traversées par le code de production (vérifié par instrumentation : compteurs d'appels réels sur `_process_frame`, `_convert_state_for_tracker`, `_run_decision_gate_flow`, `execute_action`).
- **SC-002** : une altération volontaire d'une valeur de couture (par exemple un board tronqué à la conversion) fait échouer le test avec un message nommant la couture — falsification rejouée, jamais supposée.
- **SC-003** : deux exécutions du même corpus donnent des actions identiques (déterminisme vérifié par mesure).
- **SC-004** : la suite complète reste verte et le nombre de tests augmente d'au moins 8 ; aucun test existant n'est modifié dans son intention.
- **SC-005** : le test s'exécute en CI sans service externe, sans réseau et sans solveur natif ; durée mesurée et documentée.

## Assumptions

- Le détecteur peut être doublé au niveau `analyze_frame` sans perdre la fidélité du raccord : les métadonnées produites par `FramePipeline` (qualité, régions, géométrie) sont, elles, réelles — c'est le raccord qui est testé, pas la qualité de l'image.
- `ActionController` accepte un backend injecté (`input_backend=`) : c'est le contrat existant (`action_controller.py:244`), pas une modification à introduire.
- Le corpus peut décrire la frame comme un tableau déterministe (motif ou image de synthèse) : l'OCR réel étant hors périmètre (F-08), la valeur du pot et des stacks vient de la détection doublée, pas de la lecture d'image.
- La branche de décision parallèle (`DecisionScheduler`) est hors périmètre : le rejeu utilise le chemin séquentiel (`POKER_SERIAL_DECISION=1` ou scheduler désactivé), qui est le chemin de référence pour la vérification ; le chemin parallèle garde ses tests dédiés.
