# Nature 30 — simulateur de charges de personnel

Démo de pilotage budgétaire inspirée du plan comptable suisse MCH2 (groupe 30, charges de personnel) :
une société fictive (Helvetia Horizon, CHF), trois départements, 24 mois de projections. Les responsables
construisent des scénarios, la Finance les approuve et publie. Toutes les données sont synthétiques.

Pile : Caddy (HTTPS automatique) → front Flask/HTMX → API Flask → PostgreSQL 19, identité Keycloak 26.8.
Front et API tournent sur Alpine / Python 3.15 (dépendances épinglées). Keycloak est l'image officielle
(Red Hat UBI : il n'existe pas d'image Alpine officielle). Tout est lancé par `docker compose`.

## Démarrage local (Docker)

```text
python scripts/init_env.py          # crée .env avec des secrets aléatoires (py sous Windows)
docker compose up -d --build        # ~2 min au premier démarrage (Keycloak)
docker compose --profile test run --rm smoke    # vérification de bout en bout
```

Ouvrir <https://nature30.localhost>. Caddy signe avec sa propre autorité locale : le navigateur affichera
un avertissement tant qu'elle n'est pas approuvée. Pour l'approuver (Windows) :

```text
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt nature30-local-ca.crt
certutil -addstore -user Root nature30-local-ca.crt
```

Comptes de démo (mots de passe dans `.env`, générés par `init_env.py`) : `finance`, `hr`, `manager-finance`,
`manager-rh`, `manager-it`. Le responsable d'un département ne voit que son département ; RH et Finance voient
tout ; seule la Finance publie.

`SMOKE_WORKFLOW=1` (`docker compose --profile test run --rm -e SMOKE_WORKFLOW=1 smoke`) joue aussi création →
soumission → approbation → publication : à réserver à une pile jetable.

## Déploiement sur une VM AWS (Lightsail)

1. `infra/` (Terraform) crée l'instance Ubuntu 24.04 de 2 Go, l'IP statique et les ports 22 (vos IP), 80, 443.
   Au premier boot, `infra/bootstrap.sh` installe Docker, Compose et 2 Go de swap. Aucun secret n'y figure.

   ```text
   cd infra && terraform init && terraform apply -var 'ssh_allowed_cidrs=["<votre-ip>/32"]' -var key_pair_name=<cle-lightsail>
   ```

   Sans Terraform : créer l'instance à la main (Ubuntu 24.04, 2 Go), ouvrir 80/443 et exécuter `bootstrap.sh`.
2. Un nom DNS est obligatoire pour le certificat Let's Encrypt : enregistrement A vers l'IP, ou le nom gratuit
   `<ip-avec-tirets>.sslip.io` (affiché par `terraform output sslip_host`).
3. Sur la VM :

   ```text
   git clone <votre-depot> nature30 && cd nature30
   python3 scripts/init_env.py --host <nom-dns>
   docker compose up -d --build
   docker compose --profile test run --rm smoke
   ```

   `init_env.py --host` produit un `.env` de production (pas de CA locale). Le certificat est obtenu au premier
   accès (quelques secondes). Conserver `.env` hors Git : il contient tous les secrets.

Mesure locale (Docker Desktop) : Keycloak ≈ 775 Mo, API ≈ 141 Mo, front ≈ 87 Mo, PostgreSQL ≈ 100 Mo,
Caddy ≈ 26 Mo, soit ≈ 1,1 Go au repos ; des plafonds par conteneur sont définis dans `compose.yaml`. Le
démarrage de Keycloak est le pic : garder le swap.

## Exploitation

| Besoin | Commande |
|---|---|
| État / journaux | `docker compose ps` · `docker compose logs -f web api keycloak` |
| Mise à jour | `git pull && docker compose up -d --build` (les migrations sont rejouées par le service `init`) |
| Sauvegarde | `docker compose exec -T postgres pg_dumpall -U postgres > sauvegarde.sql` (à chiffrer et stocker hors VM) |
| Remise à zéro | `docker compose down -v` (supprime données, sessions et certificats) |
| Console Keycloak | `https://<hôte>/iam/admin`, compte `KEYCLOAK_ADMIN_USER` ; limitée par `ADMIN_ALLOWED_IPS` (défaut : réseaux privés). Depuis Internet, `curl -I https://<hôte>/iam/admin/` doit répondre **403** : à vérifier après déploiement, puis renseigner votre IP (`ADMIN_ALLOWED_IPS=203.0.113.7`) pour l'utiliser |

Les mots de passe PostgreSQL, le realm et les comptes de démo ne sont appliqués qu'à la **première**
initialisation des volumes ; modifier `.env` ensuite ne les change pas (`down -v` pour repartir de zéro, ou
changer les mots de passe dans PostgreSQL/Keycloak).

## Tests

```text
pip install -r requirements-test.txt
python -m pytest -q tests          # 119 tests (API et front, SQLite + jetons RSA synthétiques)
```

Exécutés sur `python:3.15-alpine` (même base que les images). Le test de bout en bout réel est le service
`smoke` ci-dessus (Keycloak, PostgreSQL et Caddy réels).

## Contenu du dépôt

| Chemin | Rôle |
|---|---|
| `compose.yaml`, `compose.local.yaml` | Pile complète ; l'override local n'ajoute que la confiance en la CA de Caddy |
| `.env.example` | Modèle de configuration ; `scripts/init_env.py` génère `.env` |
| `deploy/` | Caddyfile, script d'initialisation PostgreSQL, realm Keycloak (comptes de démo) |
| `api/`, `web/` | Services Python (README de chacun pour le contrat et la configuration) |
| `infra/` | Terraform Lightsail + bootstrap Docker |
| `scripts/` | `init_env.py`, `smoke.py` |
| `SPECIFICATIONS.md`, `ARCHITECTURE.md` | Règles métier, sécurité, cadre juridique |

## Sécurité et limites

- Un seul port public (80/443, Caddy) ; API, PostgreSQL et Keycloak ne sont pas publiés ; réseau de données interne.
- Secrets uniquement dans `.env` (ignoré par Git, mode 0600) ; aucun mot de passe par défaut connu.
- Nœud unique : pas de haute disponibilité ; sauvegardes à votre charge ; certificats gérés par Caddy.
- La déconnexion ne ferme pas la session SSO Keycloak ; un droit retiré agit à l'expiration du jeton (15 min).
- Ce n'est ni de la paie, ni un budget voté, ni une conformité juridique : voir `ARCHITECTURE.md`.
