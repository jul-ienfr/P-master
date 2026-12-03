# Contributing

## Installation

```powershell
pip install uv
uv sync --extra dev
.\.venv\Scripts\Activate.ps1
```

Python **3.11** obligatoire (pas 3.12). Rust stable pour `gto_server` et
`python_bindings` ; `uv sync` construit l'extension native via `maturin`.

## Commandes de base

| Commande | Rôle |
|---|---|
| `uv run pytest` | Suite principale (`tests/`) |
| `uv run pytest -m "not integration"` | Sans ce qui exige un service, une base, une carte ou une session live |
| `uv run ruff check src tests scripts poker/tools` | Lint complet, tel que la CI l'applique |
| `uv run ruff format --check <fichiers>` | Formatage (ruff, pas black) |
| `cargo test --release --features zstd` | Crate solveur |
| `cargo clippy --release -- -D warnings` | Clippy bloquant |
| `cargo fmt --all --check` | Formatage Rust du crate racine |
| `cargo fmt --manifest-path python_bindings/Cargo.toml --check` | Formatage des bindings — la racine n'est pas un workspace, `fmt --all` n'y descend pas |
| `python scripts/run_refonte_ci.py` | Validation V2 complète |
| `python research/run_validation_suite.py` | Oracle randomized + rejeu |

Les commandes exactes de la CI sont dans `.github/workflows/` ; en cas de doute,
c'est la référence, pas ce tableau.

## Règles

1. **Toute modification comportementale vient avec un test.** La suite reste
   verte ; les skips sont limités à ce qui dépend de la machine (captures
   locales, GPU, base, carte).
2. **Pas de secret en clair** : placeholders `${VAR:-default}` dans les configs
   suivies, valeurs réelles en environnement ou `config.local.json` (ignoré).
   `tests/test_config_no_secrets.py` échoue sur une valeur en clair.
3. **Le chemin runtime canonique est `src/`** — `poker/` est archivé : ne pas y
   ajouter de fonctionnalité.
4. **Budget temps réel** : tout ajout au chemin chaud (vision, solveur) justifie
   sa latence. Les budgets par étage sont dans la constitution §III.
5. **Comportement stratégique protégé** : toute évolution du solveur ou de la
   décision passe par `research/run_validation_suite.py` et les gates CI.
6. **Couverture** : ne pas faire baisser le total (seuil global 52 %, seuil
   bloquant sur `src/` seul à 80 %).
7. **Un calcul porté en Rust** suit l'ordre qui a marché : refactor Python neutre
   d'abord (tests verts avant la première ligne de Rust), corpus de parité généré
   depuis cette référence, parité sur le natif **et** sur le repli, falsification
   rejouée (mutant dans le Rust → échec nommé), puis restauration. Voir
   [`docs/rust-migration-ledger.md`](docs/rust-migration-ledger.md).

## Tests

Les marqueurs pytest documentent ce qui exige une ressource :

| Marqueur | Exige |
|---|---|
| `integration` | Un service externe |
| `postgres` | Une base PostgreSQL (sinon skip) |
| `hil` | Une carte RP2040 ou le pilote Interception |
| `live` | Une session de jeu réelle ou une capture live |

`pytest -m "not integration"` suffit pour développer.

## Style

- Formatage : `ruff format` (line-length 100). `black` n'est plus utilisé.
- Imports triés (`ruff I`), pas d'import inutilisé (`F401`).
- Docstrings courtes sur les modules nouveaux ; les commentaires expliquent
  **pourquoi**, pas ce que le code fait déjà.

## Commits

Messages courts, préfixe conventionnel : `feat:`, `fix:`, `test:`, `docs:`,
`build:`, `chore:`, `ci:`. Un commit = une intention cohérente.

## Spécifications

Le développement suit SpecKit (`.specify/`) : une spec par fonctionnalité, un
plan, des tâches. Une spec ne se coche qu'avec sa preuve — test vert, gate vert,
CI verte sur le commit poussé. L'état réel de chaque spec est dans
[`docs/ETAT_DES_LIEUX.md`](docs/ETAT_DES_LIEUX.md), et son plan d'architecture
dans [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).