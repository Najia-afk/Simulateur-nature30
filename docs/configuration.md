# Configuration

Toute la configuration passe par `.env` (généré par `scripts/init_env.py`, jamais versionné, mode 0600) et par
Keycloak (comptes, rôles, département). Il n'existe aucun mot de passe par défaut.

## Variables `.env`

| Variable | Obligatoire | Rôle |
|---|---|---|
| `PUBLIC_HOST` | oui | Nom DNS public. `*.localhost` = test local avec l'autorité de certification interne de Caddy ; sinon Let's Encrypt. |
| `COMPOSE_FILE`, `COMPOSE_PATH_SEPARATOR` | oui | Fichiers Compose fusionnés : `compose.yaml` toujours ; `compose.local.yaml` (confiance en la CA locale) pour `*.localhost` ; `compose.demo.yaml` quand le mode démo est actif. |
| `TRUST_CA_FILE` | local seulement | Chemin de la CA locale dans les conteneurs (retiré par `init_env.py --host` pour un hôte public). |
| `DEMO_START` | non (`2027-01`) | Premier mois de l'horizon de 24 mois du jeu de données initial. Pris en compte uniquement à la **première** initialisation. |
| `ADMIN_ALLOWED_IPS` | non (`private_ranges`) | Syntaxe `remote_ip` de Caddy. Autorise la console Keycloak (`/iam/admin`, realm `master`) **et** l'import Golden (`POST /api/v1/roster/import`). Mettre vos IP d'administration pour un hôte public. |
| `POSTGRES_PASSWORD`, `APP_DB_PASSWORD`, `KEYCLOAK_DB_PASSWORD` | oui | Superutilisateur PostgreSQL, rôle `app` (API), rôle `keycloak`. Appliqués à la **première** initialisation du volume. |
| `KEYCLOAK_ADMIN_USER`, `KEYCLOAK_ADMIN_PASSWORD` | oui | Administrateur Keycloak (realm `master`). |
| `OIDC_CLIENT_SECRET` | oui | Secret du client `nature30-web`. |
| `WEB_SECRET_KEY` | oui | Clé du front (CSRF, cookies), ≥ 32 octets. |
| `DEMO_MODE` | non (`false`) | `true` active le sélecteur « Voir en tant que » et les comptes de démonstration. Doit être cohérent avec la présence de `compose.demo.yaml` dans `COMPOSE_FILE`. |
| `DEMO_CLIENT_SECRET`, `DEMO_PASSWORD_ADMIN/FINANCE/HR/MANAGER` | oui | Client `nature30-demo` et mots de passe des comptes de démonstration (générés ; inutiles si `DEMO_MODE=false`, mais requis par Compose). |
| `NATURE30_SILVER_PASSWORD` | non | Mot de passe de la base Silver **éphémère** du profil `elt-demo`. Ignoré par l'application ; `scripts/run_demo_elt.ps1` en génère un par exécution. |
| `IMAGE_TAG` | non (`latest`) | Tag des images construites localement. |

Après modification de `.env` : `docker compose up -d`. Les mots de passe PostgreSQL et le contenu initial du
realm Keycloak ne sont **pas** réappliqués à une installation existante (les changer dans PostgreSQL/Keycloak,
ou repartir d'un volume vierge).

## Mode démo ou mode réel

| | `init_env.py` (local) / `--demo` | `init_env.py --host …` (défaut public) |
|---|---|---|
| Comptes `admin`, `finance`, `hr`, `manager-*` | activés | **désactivés** par `keycloak-sync` à chaque démarrage |
| Client Keycloak `nature30-demo` (password grant) | activé | désactivé |
| Sélecteur « Voir en tant que » | affiché pour `admin` | absent |
| Secrets de démo dans le conteneur web | oui (`compose.demo.yaml`) | non |

Pour basculer : modifier `DEMO_MODE` **et** `COMPOSE_FILE` dans `.env`, puis `docker compose up -d`.

## Keycloak : comptes, rôles et département

Console : `https://<hôte>/iam/admin` (depuis `ADMIN_ALLOWED_IPS`), compte `KEYCLOAK_ADMIN_USER`. Realm `nature30`.

1. **Rôles de realm** : `manager`, `hr`, `finance` (et `admin` pour la démo). Ils se cumulent ; l'API prend le
   périmètre le plus large.
2. **Attribut utilisateur `department_id`** : obligatoire pour un `manager` ; identifiant numérique du département
   (`1` Finance, `2` RH, `3` IT dans le jeu initial). Sans cet attribut, un responsable n'a accès à rien.
3. **Créer un utilisateur réel** : Users → Add user, définir un mot de passe (ou fédérer votre annuaire), attribuer
   le rôle, ajouter l'attribut si nécessaire. Le claim est lu à chaque requête : un droit retiré agit au plus
   tard à l'expiration du jeton (15 minutes).
4. **Fédération / SSO d'entreprise** : Keycloak peut déléguer l'authentification (LDAP/AD, SAML, OIDC) ; les rôles
   Nature 30 restent des rôles de realm mappés par Keycloak. Le front n'exige que `realm_access.roles`,
   `department_id`, `name`, `preferred_username`.
5. **Politiques** livrées : mot de passe ≥ 12 caractères, protection anti-force brute (5 échecs), pas
   d'auto-inscription ni de réinitialisation en libre-service, jeton d'accès 15 min, session SSO 30 min
   d'inactivité / 10 h maximum. Adaptez-les dans la console ; le fichier `deploy/keycloak/nature30-realm.json`
   n'est lu qu'au premier démarrage.

## Ce qui est configurable et ce qui ne l'est pas

| Élément | Où | Statut |
|---|---|---|
| Nom public, certificats, IP d'administration | `.env` | configurable |
| Comptes, rôles, département, politiques de mot de passe, SSO | Keycloak | configurable |
| Premier mois de l'horizon | `DEMO_START` (première initialisation) | configurable |
| Personnes, équipes | import Golden (RH) pour les personnes ; départements et équipes doivent déjà exister | partiellement |
| Coefficient de charges (1,20), âge de référence (65), horizon de 24 mois, plafonds de saisie, règles de conflit | `api/roster.py`, `api/app.py`, `api/simulation.py`, `api/reconciliation.py` | **codé en dur** (voir la [feuille de route](./limites-et-feuille-de-route.md)) |
| Nom de l'organisation (« Helvetia Horizon »), libellés, langue (français) | gabarits `web/nature30/templates` | **codé en dur** |
| Création de départements et d'équipes | — | non pris en charge sans modifier le jeu initial (`api/roster.py`) |

Un déploiement réel pour une autre organisation demande donc aujourd'hui une adaptation du code (fork) pour
ces constantes ; c'est l'objet du prochain chantier « profil d'organisation ».
