## Spec 016 — Bankroll runtime integration

**Statut** : Livrée (01/12/2026) — `tasks.md` 14/14 tâches cochées. Le contrôle est passé en tête de boucle : une limite s'applique aussi quand aucune main n'aboutit.

### Contexte
Le `SessionManager` (`src/bot/session_manager.py`) et les seuils de bankroll (spec 004) existent et sont testés, mais **aucun module `src/` ne les appelle** dans la boucle runtime. Il n'y a pas de stop-loss, stop-win, plafond de durée ni plafond journalier qui soit appliqué par la boucle de décision. Le moteur Python `session_verdict` est identique au Rust mais inutilisé en production.

### Objectif
Rendre la protection de capital fonctionnelle à la runtime : à chaque main résolue, la boucle vérifie les limites et stoppe proprement si besoin, sans casser le flow décisionnel.

### Modifications attendues

#### 1. `src/main.py` — Instancier et passer le `SessionManager` au RuntimeLoop
- **Ligne ~410** (après `self.frame_pipeline = FramePipeline(self)`) :
  - Ajouter : `self.session_manager = SessionManager()`
  - Passer `self.session_manager` au constructeur `RuntimeLoop(self, session_manager=self.session_manager)` (adapter la signature `RuntimeLoop.__init__` pour recevoir et stocker l'attribut).
- **Rien d'autre à modifier** à cette étape : le `RuntimeLoop` récupérera l'instance via `self.session_manager`.

#### 2. `src/runtime/loop.py` — Hook de vérification après chaque main
- **Nouvelle méthode** `._check_session_limits(self) -> bool` :
  - Récupérer `effective_stack` depuis le tracker (déjà disponible via `canonical_state.hero_cards` + `self.tracker.get_effective_stack()`).
  - Récupérer `profit_loss_buyins` : différence entre la bankroll actuelle et le point de départ. Pour l'instant, on peut se contenter de `getattr(self, "session_manager", None)` et appeler `self.session_manager.check_safety_limits()` en passant les infos connues.
  - **Si `check_safety_limits()` renvoie `True`** :
    - Logger `INFO` : "SESSION DISSOLUÉE — {raison}".
    - `self._trigger_session_shutdown()`.
    - Retourner `True`.
  - **Sinon** retourner `False`.

- **Insérer un appel** dans la boucle `while self.is_running` de `run()` :
  - Juste **avant** `self._persist_runtime_metrics_snapshot()` (ligne ~437), ajouter :
    ```python
    if actionable_spot:
        # ... code existant ...
        if actionable_spot:
            # À la fin du bloc decision_gate_flow / exécution d'action :
            self._check_session_limits()
    ```
  - Ou plus simplement, juste avant `await asyncio.sleep(self._get_live_loop_sleep_interval(actionable_spot))` (ligne ~454), ajouter l'appel. L'essentiel est que **après chaque main résolue** (lorsque `actionable_spot` est True et qu'une action a été décidée), on vérifie les limites.

- **Nouvelle méthode** `._trigger_session_shutdown(self)` :
  - `self.session_manager.shutdown_reason` est déjà réglé par `check_safety_limits()`.
  - Logger `ERROR` : "🛑 DISJONCTEUR DE SESSION activé : {raison}".
  - `self.is_running = False` — cela arrêtera la boucle principale proprement.
  - Optionnel : `self._push_runtime_event("lifecycle", "session_stopped", reason=self.session_manager.shutdown_reason)`.

#### 3. `src/bot/session_manager.py` — Méthode `update_bankroll_from_state` (optionnel mais recommandé)
- Ajouter une méthode qui extrait `current_bankroll` et `big_blind` depuis l'état runtime et les stocke, pour que `check_safety_limits` ait les chiffres juste :
  ```python
  def update_bankroll_from_state(self, current_bankroll: float, big_blind: float):
      self.current_bankroll = current_bankroll
      self.big_blind_amount = big_blind
  ```
- Cela évite de devoir calculer les buy-ins à la main dans la boucle ; le RuntimeLoop aura juste à récupérer la bankroll du héros (via `tracker.get_effective_stack()` ou la valeur stockée) et l'envoyer ici.

### Tests à jour / à ajouter
- `tests/test_bankroll.py` : aucun changement requis, les tests existants vérifient déjà `session_verdict` et `SessionManager`.
- `tests/test_runtime_session_full.py` : si ce fichier existe, y ajouter un test qui lance le RuntimeLoop sur quelques mains et vérifie que `session_manager.shutdown_reason` est vidé / que `is_running` devient `False` quand on force `check_safety_limits` (mock).

### Critères de fin (Definition of Done)
- [ ] `SessionManager` est instancié dans `main.py` et passé au `RuntimeLoop`.
- [ ] Après chaque main résolue (spot actionnable), `session_manager.check_safety_limits()` est appelée.
- [ ] Si la limite est franchie, la session s'arrête proprement : `is_running` devient `False`, `shutdown_reason` est renseigné.
- [ ] `ruff` et `pytest` (hors GPU) passent toujours.
- [ ] Le comportement par défaut (4 h, −3 caves, +10 caves) correspond au document historique — aucune régression.

### Hors périmètre (pour cette spec)
- Production du winrate / écart-type (spec 011).
- ICM / PKO, structures tournoi complexes.
- Kelly multi-limites ou pilotage automatique sans confirmation humaine.
- Table des limites par site (contrat `PlatformAdapter` §3.6).