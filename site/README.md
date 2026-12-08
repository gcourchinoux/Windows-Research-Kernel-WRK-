# Site de documentation — Windows NT Internals

Ce projet utilise **MkDocs Material** (français, thème clair/sombre, recherche, navigation par composant). Le fichier canonique est [WINDOWS_NT_ARCHITECTURE.md](../WINDOWS_NT_ARCHITECTURE.md), à la racine du dépôt. Le script prepare.py le découpe en chapitres, convertit les liens de sources en liens GitHub et génère les 23 graphes SVG avec Graphviz. Aucun code C du noyau n'est copié dans le site publié.

## Publication GitHub Pages

1. Dans le dépôt GitHub, ouvrir **Settings → Pages**.
2. Dans **Build and deployment → Source**, sélectionner **GitHub Actions**.
3. Dans **Actions → Deploy NT documentation**, cliquer **Run workflow**, sur master.
4. Quand le déploiement est vert, ouvrir https://gcourchinoux.github.io/Windows-Research-Kernel-WRK-/

Le workflow construit et déploie le site lors des modifications du guide, du dossier site/ ou du workflow. GitHub Pages doit être activé par un administrateur. Le site est public ; il ne publie que les fichiers générés de documentation.

## Développement local

Prérequis : Python 3.11+, Graphviz (dot disponible dans PATH). Depuis la racine du dépôt :

```bash
cd site
python -m venv .venv
# Linux/macOS :
source .venv/bin/activate
# Windows PowerShell, à la place :
# .\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python prepare.py
python -m mkdocs serve
```

Ouvrir http://127.0.0.1:8000/. Pour produire le HTML statique :

```bash
python prepare.py
python -m mkdocs build --strict
```

Les pages Markdown et les SVG intermédiaires se trouvent dans generated/docs/ ; le site HTML final dans build/. Ces dossiers sont ignorés par Git. Après une modification du guide canonique, relancer prepare.py ; MkDocs surveille ensuite les pages générées. Si le nombre de chapitres ou graphes change, ajuster EXPECTED, le compteur de graphes et la navigation dans mkdocs.yml.

## Installation de Graphviz

- Ubuntu/Debian : sudo apt install graphviz
- macOS : brew install graphviz
- Windows : installer Graphviz (https://graphviz.org/download/) et ajouter son dossier bin au PATH.

Vérifier avec dot -V.
