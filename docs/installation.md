# Installation

## 1. Prérequis

| Besoin | Local (poste de travail) | Serveur (VM) |
|---|---|---|
| Docker Engine + Compose v2 | Docker Desktop (Windows/macOS) ou Docker Engine (Linux) | Docker Engine ≥ 24, Compose v2 |
| Mémoire | 4 Go libres (≈ 1,1 Go au repos, pic Keycloak au démarrage) | 2 Go RAM + 2 Go de swap minimum |
| Python | 3.x quelconque, uniquement pour `scripts/init_env.py` (bibliothèque standard) | idem |
| Réseau | Port 443 libre (et 80) | 80 et 443 ouverts vers Internet, nom DNS pointant vers la VM |
| Git | pour cloner le dépôt | idem |

Aucun compte externe, service cloud ou licence n'est nécessaire. Le dépôt ne contient aucune donnée réelle.

## 2. Démarrage local en 5 commandes

```text
git clone https://github.com/Najia-afk/Simulateur-nature30.git nature30
cd nature30
python scripts/init_env.py            # crée .env (secrets aléatoires, mode démo activé pour *.localhost)
docker compose up -d --build          # ~2 minutes au premier démarrage (Keycloak)
docker compose --profile test run --rm smoke   # vérification de bout en bout : doit afficher « 0 failure(s) »
```

Puis ouvrir <https://nature30.localhost>.

### Certificat local

Caddy signe avec sa propre autorité. Pour supprimer l'avertissement du navigateur, approuver cette autorité
(Windows ; adapter pour macOS/Linux) :

```text
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt nature30-local-ca.crt
certutil -addstore -user Root nature30-local-ca.crt
```

### Comptes de démonstration

Les mots de passe sont générés dans `.env` (`DEMO_PASSWORD_*`) et ne sont jamais affichés. Le plus simple est de
se connecter avec `admin` puis d'utiliser le sélecteur **« Voir en tant que »** pour prendre l'identité d'un
autre compte sans ressaisir de mot de passe.

| Compte | Rôle | Périmètre |
|---|---|---|
| `admin` | Administrateur de la démo | aucune donnée métier ; bascule vers les autres comptes |
| `finance` (Sébastien Corboz) | Finance | tout lire, approuver/refuser, publier |
| `hr` (Stéphane Rapin) | RH | tout lire, historique des publications, import Golden |
| `manager-finance`, `manager-rh`, `manager-it` | Responsable de département | son département : lire, créer et soumettre des scénarios |

### Données d'exemple

La base est créée avec 49 personnes fictives (Finance 12, RH 20, IT 17) et une référence sur 24 mois à partir de
`DEMO_START` (défaut `2027-01`). Pour obtenir aussi des scénarios dans tous les états (brouillon, soumis,
approuvé, refusé, publié) :

```text
docker compose --profile test run --rm smoke python /scripts/demo_data.py
```

Pour ajouter 300 personnes fictives supplémentaires via le pipeline de données, voir
[Pipeline de données et import](./pipeline-donnees.md).

## 3. Déploiement sur un serveur

1. **Provisionner la VM.** Avec Terraform (`infra/`, AWS Lightsail, voir [infra/README.md](../infra/README.md)) ou à la
   main : Ubuntu 24.04, 2 Go RAM, Docker, Compose, swap de 2 Go, ports 80/443 ouverts, SSH restreint à vos IP.
2. **Nom DNS.** Enregistrement A vers l'IP, ou le nom gratuit `<ip-avec-tirets>.sslip.io`. Let's Encrypt
   délivre le certificat au premier accès.
3. **Installer.**

   ```text
   git clone <votre-depot> nature30 && cd nature30
   python3 scripts/init_env.py --host nature30.example.org          # mode démo désactivé (recommandé)
   # ou : python3 scripts/init_env.py --host nature30.example.org --demo   # avec le sélecteur de comptes
   docker compose up -d --build
   docker compose --profile test run --rm smoke
   ```

4. **Vérifier l'exposition.** Depuis Internet, `curl -I https://<hôte>/iam/admin/` doit répondre **403** (console
   Keycloak réservée à `ADMIN_ALLOWED_IPS`). Renseigner ensuite votre IP d'administration dans `.env`
   (`ADMIN_ALLOWED_IPS=203.0.113.7`) puis `docker compose up -d`.
5. **Créer les vrais comptes** dans Keycloak et désactiver les comptes de démonstration : voir
   [Configuration › Keycloak](./configuration.md#keycloak--comptes-rôles-et-département).

Sans `--demo`, le compte `admin`, le client Keycloak de démonstration et le sélecteur « Voir en tant que »
sont désactivés : c'est le réglage attendu pour un hôte public.

## 4. Mise à jour

```text
git pull
docker compose up -d --build
```

Le service `init` rejoue les migrations de schéma (Alembic) avant que l'API ne redémarre ; les données sont
conservées. Lire le [CHANGELOG](../CHANGELOG.md) avant une mise à jour : il signale les nouvelles variables
`.env` (toutes optionnelles sauf mention contraire) et les changements de comportement.

## 5. Arrêt, remise à zéro, désinstallation

| Action | Commande | Effet |
|---|---|---|
| Arrêter | `docker compose down` | conteneurs arrêtés, données conservées |
| Remettre à zéro | `docker compose down -v` | **supprime** base, sessions, certificats et comptes Keycloak |
| Désinstaller | `docker compose down -v --rmi local` puis supprimer le dossier | tout est retiré |

Avant une remise à zéro, faire une sauvegarde : voir [Exploitation › Sauvegarde](./exploitation.md#sauvegarde-et-restauration).

## 6. Installation pour le développement

```text
pip install -r requirements-test.txt                       # Python 3.15 : API et front
python -m pytest -q tests/api tests/web tests/test_init_env.py
py -3.14 -m venv .venv-elt                                 # Python 3.14 : pipeline Arrow/dbt (dbt ne supporte pas encore 3.15)
.venv-elt/Scripts/pip install -r data_pipeline/requirements.txt pytest==9.2.0
.venv-elt/Scripts/python -m pytest -q tests/data_pipeline
```

Sans Python 3.15 installé, exécuter les tests dans un conteneur `python:3.15-alpine` (c'est ce que fait l'intégration
continue, `.github/workflows/ci.yml`). Voir aussi [CONTRIBUTING.md](../CONTRIBUTING.md).
