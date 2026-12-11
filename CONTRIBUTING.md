# Contribuer à Nature 30

*English summary: Apache-2.0 contributions welcome. Run the Python 3.15 API/web tests and the Python 3.14 pipeline
tests before opening a pull request, keep data synthetic, keep business rules auditable (no arbitrary SQL or
code in configuration), and document contract changes in `api/README.md`.*

## Principes

1. **Données synthétiques uniquement.** Aucune personne, salaire, identifiant ou source réelle dans le code, les
   fixtures, les tests, les captures ou les issues.
2. **Règles métier auditables.** Les règles vivent dans le code versionné et testé (`api/simulation.py`,
   `api/reconciliation.py`, `data_pipeline/models/*.sql`) ou dans une configuration validée par schéma ; jamais de
   SQL ou de code arbitraire fourni à l'exécution.
3. **L'API est la barrière.** L'interface masque, l'API refuse : toute nouvelle action passe par
   `api/permissions.py` et un test d'autorisation par rôle et par département.
4. **Contrats explicites.** Tout changement de réponse HTTP, de schéma d'import ou de manifeste est documenté
   dans `api/README.md` / `README.md` et couvert par un test ; les changements de base passent par une migration
   Alembic (`api/migrations/versions/`).
5. **Pas de certification implicite.** Les textes évoquent le MCH2, la nLPD ou la LIPAD comme *inspiration* ou
   *cadre* ; ne jamais affirmer une conformité.

## Mise en place

```text
python scripts/init_env.py            # .env local avec secrets aléatoires
docker compose up -d --build          # pile complète (Caddy, Keycloak, API, front, PostgreSQL)
pip install -r requirements-test.txt  # Python 3.15 : tests API et front
python -m pytest -q tests/api tests/web tests/test_init_env.py
py -3.14 -m venv .venv-elt && .venv-elt/Scripts/pip install -r data_pipeline/requirements.txt pytest==9.2.0
.venv-elt/Scripts/python -m pytest -q tests/data_pipeline      # pipeline Arrow/dbt (Python 3.14)
```

Sans Python 3.15 local, exécuter les tests dans `python:3.15-alpine` comme le fait `.github/workflows/ci.yml`.

## Pull requests

- Une PR = un sujet ; description en français ou en anglais avec le *pourquoi*, les tests ajoutés et les
  impacts de contrat.
- Les tests existants doivent passer ; ajouter des cas pour chaque comportement nouveau ou corrigé.
- Préserver les plafonds de ressources et l'isolation réseau de `compose.yaml` (le pipeline ne doit jamais
  pouvoir joindre la base applicative).
- Ne jamais committer `.env`, des clés, des certificats ou des états Terraform (`.gitignore` les exclut).
- Les commits et PR sont sous licence Apache-2.0 ; en contribuant vous acceptez que votre contribution soit
  distribuée sous cette licence.

## Signalement de sécurité

Voir [SECURITY.md](./SECURITY.md) : jamais d'issue publique pour une vulnérabilité.
