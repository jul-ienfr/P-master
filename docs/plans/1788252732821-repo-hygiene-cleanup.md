# Nettoyage & hygiène du repo Poker-master

**Statut : Non exécuté** (vérifié le 2026-12-01).
> `doc/` intact (19 fichiers), pas de `docs/assets/`, pas de `archive/doc/` ; `.gitignore` non renforcé. Candidat à une spec `019-repo-hygiene`. Voir `docs/PLANS_REGISTRY.md`.

---


**Objectif** : éliminer les artefacts du dépôt, consolider la doc, renforcer `.gitignore`, sans toucher au code runtime.
**Contrainte** : aucune modification de logique ; les chemins d'exécution (scripts, CI) doivent rester fonctionnels.

## État des lieux (vérifié)

- `.gitignore` ignore déjà : `target/`, `node_modules`, `dist`, `wheelhouse/`, `log/` (singulier), `.venv`, `.pytest_cache`, `__pycache__/`, `*.pyc`.
- Manque à `.gitignore` : `logs/` (pluriel, distinct de `log/`), `tmp_repro_test/`, `.claude/`, `runs/`, `models/`, `dataset/`, `.coverage`.
- `doc/` = 19 fichiers : médias (png/gif/jpg/mp4) + 4 vieux markdown de planification V1 (`PLAN_V1_CONSOLIDE_ET_GO_LIVE.md`, `REFONTE_MAXIMALISTE_CHECKLIST.md`, `SHADOW_MODE_PROCEDURE.md`, `YOLO_PIPELINE.md`). Ce n'est PAS un doublon de `docs/` (doc texte courante, 7 fichiers).
- `tessdata/` : données OCR Tesseract — dépendance runtime probable, à conserver trackée sauf vérification contraire.
- Les commandes `git` étaient bloquées en session de planification : l'étape 0 re-vérifie ce qui est réellement tracké.

## Décisions prises (défauts appliqués sauf contre-ordre)

1. `doc/` → médias déplacés dans `docs/assets/`, les 4 md legacy vers `archive/doc/`, puis suppression de `doc/`.
2. `models/`, `runs/`, `dataset/` → ignorés (artefacts générés), avec README d'une ligne dans chaque dossier expliquant comment les régénérer (scripts `scripts/train_*.py`, `scripts/prepare_yolo_dataset.py`).
3. `tessdata/` → reste tracké si requis par l'OCR au runtime (vérifier étape 2) ; sinon ignoré.
4. Pas de réécriture d'historique git (pas de `filter-repo`) : trop invasif pour ce périmètre.

## Tâches ordonnées

### 1. Audit des fichiers trackés (prérequis)
- `git ls-files -- logs/ tmp_repro_test/ .claude/ models/ dataset/ runs/ tessdata/ doc/ .coverage`
- Noter la sortie : elle détermine quels `git rm --cached` sont nécessaires aux étapes 3-4.

### 2. Vérifier les dépendances runtime aux dossiers
- Grep des références à `tessdata`, `models/`, `dataset/`, `runs/` dans `src/`, `poker/`, `gto_server/`, `scripts/`, `.github/workflows/`, `docker-compose*.yml`.
- Si un chemin tracké est requis au premier lancement (ex. `tessdata`), le garder tracké ; sinon l'ignorer.

### 3. Renforcer `.gitignore`
Ajouter (section dédiée en fin de fichier) :
```
/logs/
/tmp_repro_test/
/.claude/
/coverage/
.coverage
/models/
/runs/
/dataset/
*.mp4
```
- Ne PAS ajouter `/doc/` ni `docs/assets/` : ces médias sont destinés à rester trackés (documentation visuelle).

### 4. Dé-tracker les artefacts trackés (selon sortie étape 1)
- `git rm -r --cached <chemin>` pour chaque répertoire de l'étape 1 confirmé tracké et devant être ignoré.
- Ne jamais utiliser `git rm` sans `--cached` ici (les fichiers locaux doivent rester sur disque).

### 5. Consolider `doc/`
- `git mv doc/*.md archive/doc/` (créer `archive/doc/` si absent ; `archive/` existe déjà).
- `git mv doc/<chaque média> docs/assets/` (créer `docs/assets/`).
- Supprimer `doc/` vide.
- Grep des références aux chemins `doc/` dans markdown et code ; mettre à jour les liens cassés (README, docs, site web).

### 6. Supprimer les résidus non trackés
- Supprimer `tmp_repro_test/` du disque s'il n'est pas tracké (confirmé étape 1).
- Supprimer `__pycache__/` racine et `.coverage` du disque (déjà ignorés).

### 7. Garde-fou optionnel (léger)
- Ajouter dans un workflow CI existant (`.github/workflows/`) un job `git status --porcelain` échouant si des artefacts connus (`logs/`, `*.log`, `tmp_repro_test/`) apparaissent trackés. À ignorer si la structure CI existante ne s'y prête pas.

## Validation

1. `git status --short` : seuls les changements voulus (`.gitignore`, moves doc/, deletions index).
2. `git check-ignore -v logs/x tmp_repro_test/y .claude/z` : chaque chemin retourne la règle d'ignore.
3. `git ls-files | Select-String 'logs/|tmp_repro_test|\.claude|models/|runs/'` : vide.
4. Tests non régressés : `pytest tests/` et `cargo test` (selon commandes du repo, cf. `CONTRIBUTING.md`).
5. Lancer un script d'entrée (`lancer.cmd` ou équivalent V2) en dry-run pour confirmer qu'aucun chemin supprimé n'est requis.

## Risques

- **Références cassées vers `doc/*.png|gif|mp4`** (README, website) → atténué par le grep de l'étape 5.
- **Nouveaux clones sans `models/`/`dataset/`** → documenté par les README d'étape 2/3 ; les scripts de training restent la source de vérité.
- **`git rm --cached` sur un fichier requis au runtime** → bloqué par la vérification étape 2 avant toute suppression.

## Hors périmètre

- Réécriture d'historique / suppression des blobs déjà commités.
- Migration des gros binaires vers Git LFS (à envisager dans un plan séparé si le poids du clone devient un problème).
- Audit licence AGPL et fiabilisation V2 (autres plans).
