# Politique de sécurité / Security policy

*English summary: report vulnerabilities privately (GitHub “Report a vulnerability” on this repository or a
private message to the maintainer), never in a public issue. Use synthetic data only; never attach real HR or
payroll records, tokens or `.env` contents. We acknowledge reports within 7 days.*

## Signaler une vulnérabilité

- Utiliser la fonction **« Report a vulnerability »** (Security → Advisories) du dépôt GitHub, ou contacter
  la personne mainteneuse en privé. **Ne pas ouvrir d'issue publique.**
- Décrire l'impact, les étapes de reproduction et la version (commit) concernée.
- N'envoyer **que des données synthétiques** : jamais de données RH ou salariales réelles, de jetons, de mots de
  passe ni de contenu de `.env`.
- Accusé de réception sous 7 jours ; correction publiée dans le dépôt avec mention dans le journal des versions.

## Périmètre

| Dans le périmètre | Hors périmètre |
|---|---|
| `api/`, `web/`, `data_pipeline/`, `scripts/`, `deploy/`, `compose*.yaml`, `infra/` | Vulnérabilités des images tierces (Keycloak, PostgreSQL, Caddy) déjà publiées par leurs éditeurs |
| Contournement des droits par rôle ou département, fuite de salaires, CSRF/XSS/SQLi, exposition de secrets | Déni de service volumétrique sur un déploiement de démonstration |
| Mode démo « Voir en tant que » | Résultats d'outils automatiques sans démonstration d'impact |

## Hypothèses de sécurité

Un seul port public (Caddy), API et bases non publiées, OIDC code + PKCE, jetons RS256 vérifiés à chaque requête,
droits appliqués par l'API (`api/permissions.py`), aucune donnée personnelle réelle. Le mode démo (`DEMO_MODE`)
n'est pas conçu pour des données réelles. Détails : `ARCHITECTURE.md`.
