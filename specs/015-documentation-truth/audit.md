# Audit des écarts documentaires — 2026-12-01

| Affirmation | Fichier:ligne | Réalité vérifiée | Correctif |
|---|---|---|---|
| `SessionManager` branché sur le moteur Rust | audit §3.5, F-07 | **Non** : aucun import de `session_manager` dans `src/`. Le moteur de bankroll existe (`src/bot/bankroll.py`) mais n'est appelé nulle part dans la boucle de décision. | Corriger la doc : moteur livré et testé, branchement runtime **non fait**. La preuve : `grep -rn "stop_loss\|max_session\|bankroll"` ne retourne que des définitions de module, pas d'appels runtime. |
| `003-scientific-validity` dans le tableau du programme | audit §9 (ligne 115) | **Non** : dossier absent `specs/003-*` ; spec réelle est `011`. | Retirer du tableau ; renver les renvois existants à `011`. |
| `Qt` et `TensorFlow` dépendances du README | `README.md:367-370` | **Non** : absents de `pyproject.toml` ; `onnxruntime-gpu`, `torch`, `ultralytics` sont les seules dépendances AI/GPU. | Retirer les lignes `Qt`, `TensorFlow` du README `Known limits`. |
| `multi-way non géré` dans le README | `README.md:371` | **Non** : MCCFR 3–6 spots couverts par spec `002` (`src/runtime/policy_compare.py`) ; `cargo test --lib` inclut les tests multiway. | Corriger : « multi-way postflop solving couvert par le solver Rust + spec `002`. » |
| `PokerStars + PartyPoker` profils documentés | `README.md`, config.json | **Partiel** : `config.json` liste `active_site=pokerstars` ; `site_profiles` a `['PokerStars', 'Winamax']`. GGPoker non présent dans l'arbre fichiers. | Corriger README : mentionner `PokerStars` et `Winamax` ; enlever GGPoker. |
| Six plans `.kilo/plans/` non versionnés | `.gitignore:48` | **Vérifié** : ignorés par git, six plans répertoriés avec statut mixte (4 exécutés, 1 partiel, 1 non exécuté). | Créer `docs/PLANS_REGISTRY.md` ; migration hors scope. |
| Spec `014` : 18 tests, commit non poussé | `f1197c3`, `tasks.md` | **Vérifié** : 10 tests verts, `tasks.md` 18/18 cochées, état des lieux note commit non poussé. | Documenter dans l'état des lieux ; pousser le commit séparément. |
