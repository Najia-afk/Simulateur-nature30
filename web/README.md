# Front Nature 30

Flask / Jinja / HTMX (servi localement), Gunicorn sur Alpine / Python 3.15. Le front ne lit pas la base
métier : il appelle l'API avec le jeton de l'utilisateur et n'en déduit aucune permission.

## Configuration

| Variable | Description |
|---|---|
| `WEB_SECRET_KEY` | Secret d'au moins 32 octets (CSRF, cookies). |
| `OIDC_ISSUER` | Issuer exact du realm Keycloak, HTTPS. |
| `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET` | Client confidentiel ; sans secret, client public PKCE. |
| `OIDC_REDIRECT_URI` | `https://<hôte>/auth/callback`, enregistrée exactement dans Keycloak. |
| `API_BASE_URL` | HTTPS, ou HTTP uniquement vers un nom de service Docker sans point (`http://api:8000`). |
| `SESSION_DB_PATH` | Fichier SQLite de sessions, dans un répertoire privé inscriptible. |
| `DEMO_MODE`, `DEMO_CLIENT_SECRET`, `DEMO_PASSWORD_FINANCE/HR/MANAGER` | Démo uniquement (fournis par `compose.demo.yaml`) : active le sélecteur « Voir en tant que » de l'administrateur. Absents ou `DEMO_MODE` différent de `true` : fonction désactivée. |

Toutes les URL OIDC doivent être HTTPS, sans identifiants, requête ni fragment.

## Sécurité

Authorization code + PKCE S256, signature RS256 ; état, nonce, issuer, audience et expiration validés.
Cookie `__Host-nature30` (`Secure`, `HttpOnly`, `SameSite=Lax`) ne contenant qu'un identifiant aléatoire ;
le jeton d'accès reste côté serveur dans SQLite (volume privé `0700`, chiffrement du disque et sauvegardes
protégées à votre charge). Session de 30 minutes maximum, plus courte si le jeton expire ; pas de refresh
token. La déconnexion supprime la session locale puis redirige vers la fin de session Keycloak
(`id_token_hint`, retour sur `/login`), ce qui ferme aussi la session SSO du navigateur. En-têtes CSP stricte,
`X-Frame-Options: DENY`, `no-store`. `/health` est public et ne vérifie que le processus.

## Tests

Depuis la racine : `pip install -r requirements-test.txt && python -m pytest -q tests/web`.

## Fonctionnalités

Connexion OIDC, projections mensuelles et graphique (nature 30 dont salaires 301 et charges 305 à titre indicatif /
externe), effectifs par équipe avec recherche/retraite côté serveur, pages de 50 (maximum 100), totaux de
département indépendants des filtres et champs salariaux protégés par rôle, lien « Créer le scénario », six types
de scénarios avec aperçu sur la base courante, soumission et décision avec confirmation, composition Finance
empilable entre pages avec aperçu combiné sans écriture et confirmation explicite, historique des publications,
page « Rôles » (mes droits et catalogue). Le menu et les
boutons suivent les permissions renvoyées par l'API (`/me`) ; l'API reste la seule barrière. En mode démo,
l'administrateur bascule vers un compte de démonstration avec un vrai jeton de ce compte ; un bandeau l'indique
et « Revenir à l'administrateur » ferme la session simulée. Après une erreur de publication incertaine, vérifier
la liste avant de réessayer.
