# Nature 30 — architecture, sécurité et cadre juridique

## Métier

Dans le plan comptable MCH2 des cantons et communes, le groupe **30** désigne les charges de personnel
(rémunérations et cotisations patronales, notamment). La société fictive de la démo utilise un référentiel
**inspiré** du MCH2 : ni certification comptable, ni calcul de paie. Les vues distinguent nature 30, hors
nature 30 (prestations externes) et total. Sources : [plan comptable MCH2 (SRS-CSPCP)](https://srs-cspcp.ch/sites/default/files/pages/srs-cspcp-plan-comptable-et-classification-fonctionnelle-mch2-v1_2023_12_12-clean.pdf),
[budget de l'Université de Genève](https://www.unige.ch/rectorat/static/budget-2013.pdf).

## Composants

```text
Navigateur ──HTTPS──► Caddy ──► Keycloak (/iam)
                        └─────► Front Flask + HTMX ──HTTP privé──► API Flask ──► PostgreSQL
                                        │                              ▲
                                        └── OIDC (code + PKCE) ────────┘ JWT RS256 vérifié
```

| Composant | Image | Rôle |
|---|---|---|
| Caddy 2.11 | `caddy:2.11-alpine` | Seul point d'entrée, TLS automatique, route `/iam` vers Keycloak et le reste vers le front ; ferme aux IP publiques la console d'administration Keycloak (`ADMIN_ALLOWED_IPS`) et le endpoint `/token` (appelé seulement par nos services) |
| Front | Alpine / Python 3.15 | Sessions côté serveur (SQLite), formulaires, graphique SVG, appels API avec le jeton de l'utilisateur |
| API | Alpine / Python 3.15 | Vérifie chaque jeton (signature, issuer, audience, expiration), rôles et département ; calculs, workflow, publication, audit |
| PostgreSQL 19 | `postgres:19-alpine` | Deux bases et deux rôles distincts : `app` (API) et `keycloak` |
| Keycloak 26.8 | image officielle | OIDC ; realm importé au premier démarrage ; le service `keycloak-sync` (one-shot, idempotent) active ou désactive à chaque démarrage le client de démo et le compte `admin` selon `DEMO_MODE` |

Réseaux Docker : `front` (Caddy, front, API, Keycloak) et `data` (API, PostgreSQL, Keycloak, `init`), ce
dernier **interne** (sans accès sortant). Les services ne publient aucun port ; Caddy publie 80, 443 (TCP) et
443 (UDP, HTTP/3). Les noms internes (`api`, `postgres`, `keycloak`) restent en HTTP privé ; l'URL publique
de l'issuer est résolue en interne vers Caddy par un alias, pour que navigateur et services voient le même
issuer HTTPS. Les réseaux Docker ne remplacent pas un pare-feu : sur la VM, seuls 22 (vos IP), 80 et 443
sont ouverts par Terraform.

## Rôles et données

| Rôle Keycloak | Droits |
|---|---|
| `manager` (+ `department_id`) | Lit son département et ses salaires ; crée et soumet ses scénarios |
| `hr` | Lecture globale, salaires compris, historique des publications |
| `finance` | Lecture globale, salaires compris ; approuve/refuse (jamais son propre scénario) ; publie |
| `admin` (démo) | Aucun accès métier ; simule un compte de démonstration si `DEMO_MODE=true` |

Classification opérationnelle : référentiels de démo, projections internes, données individuelles RH
(confidentielles par conception), secrets techniques. Les salaires de la démo sont fictifs.

## Sécurité implémentée

- OIDC code + PKCE S256 ; jetons RS256 ; aucun mode de contournement ; accès refusé si Keycloak est injoignable.
- Cookie `__Host-` Secure/HttpOnly/SameSite, CSRF sur tout formulaire, CSP stricte, HSTS, `no-store`.
- Jeton d'accès conservé côté serveur uniquement ; session ≤ 30 min ; jeton de 15 min.
- Rôles contrôlés par l'API à chaque requête à partir d'un catalogue de permissions unique ; erreurs internes sans détail ni donnée ; corps limités en taille.
- Audit métier transactionnel (création, soumission, décision, publication) avec identifiant de corrélation.
- Front et API non privilégiés (UID 10001), sans socket de contrôle Gunicorn ; journaux plafonnés (3 × 10 Mo).
- Secrets : `.env` seul ; PostgreSQL ne crée les rôles qu'à l'initialisation ; realm sans secret en clair dans Git
  (placeholders résolus par Keycloak depuis l'environnement).

### Simulation de compte (démo)

L'administrateur peut basculer vers un compte de démonstration. Le front obtient un **vrai jeton** de ce compte
(client Keycloak dédié `nature30-demo`, password grant) : l'API applique donc exactement les droits du compte
simulé. Garde-fous : la permission `identity:simulate` est vérifiée par l'API sur le jeton d'origine ; le jeton
simulé dure 10 minutes et sa session Keycloak est fermée au retour, au logout et à l'expiration ; chaque bascule
est journalisée (identifiant de l'admin, compte simulé, IP) ; `DEMO_MODE=false` désactive la fonction côté front
**et** côté Keycloak (client et compte `admin`, via `keycloak-sync`) ; les mots de passe de démo ne sont injectés
dans le conteneur web que par `compose.demo.yaml` ; le endpoint `/token` est fermé aux IP publiques. Limites : les
actions du compte simulé sont auditées sous l'identité de ce compte (pas de claim d'acteur) ; l'admin n'a pas de
second facteur ; à ne pas activer avec des données réelles.

Non implémenté : audit des lectures et refus, stockage d'audit en ajout seul, journaux JSON structurés,
cache, déconnexion SSO, révocation immédiate des droits, sauvegarde automatique.

## Cadre juridique (revue au 8 décembre 2026)

Cette démo ne traite **aucune donnée personnelle réelle** : personnes, salaires et comptes sont fictifs.
Les points ci-dessous servent à cadrer un usage réel ; ils ne constituent ni avis juridique ni certification.

- **LPD fédérale révisée (nLPD)**, en vigueur depuis le 1er septembre 2023 : s'applique aux organismes privés
  et aux organes fédéraux pour les données de personnes physiques.
- **LIPAD genevoise** (information du public, accès aux documents, protection des données) : la **révision a
  été adoptée par le Grand Conseil le 3 mai 2024** pour s'aligner sur la nLPD, le RGPD et la Convention 108+.
  Elle s'applique aux institutions publiques genevoises (et à certaines institutions privées pour la
  transparence) ; son champ matériel couvre les données des personnes physiques et morales. Le règlement
  d'application (RIPAD) est en consultation depuis le 1er avril 2026 ; les sources consultées n'indiquent pas
  de date d'entrée en vigueur fixée par le Conseil d'État, ni de délai transitoire. **À revérifier avant tout
  usage réel** auprès du conseiller LIPAD / préposé cantonal.
  Sources : [swissprivacy.law](https://swissprivacy.law/326/),
  [consultation RIPAD (ge.ch)](https://www.ge.ch/document/consultation-du-1er-avril-2026-avant-projet-reglement-modifiant-reglement-application-loi-information-du-public-acces-aux-documents-protection-donnees-personnelles-ripad-cours),
  [texte en vigueur](https://silgeneve.ch/legis/data/rsg_a2_08.htm).

Principes de la nLIPAD (art. 35) et correspondance dans l'application :

| Principe | État dans la démo |
|---|---|
| Licéité, bonne foi | Non applicable : données fictives, aucune base légale inventée |
| Proportionnalité, minimisation | Accès par rôle et département ; salaires limités à RH, Finance et au responsable du département |
| Finalité déterminée | Pilotage budgétaire des charges de personnel (documenté ici et dans `SPECIFICATIONS.md`) |
| Exactitude | Contrôles de cohérence de l'horizon et des sources à la création, à l'approbation et à la publication |
| Destruction ou anonymisation | **Non implémentée** : aucune durée de conservation ni purge (à définir pour un usage réel) |
| Violation de sécurité (notification) | **Non implémentée** : procédure organisationnelle à prévoir (conseiller LIPAD, préposé) |

Pour un usage réel il faudrait en plus : inventaire des traitements, durées de conservation, procédure
d'accès et de rectification, analyse d'impact si nécessaire, audit des lectures, hébergement et sous-traitance
(AWS) examinés par un juriste.

## Infrastructure

Terraform (`infra/`) provisionne une instance Lightsail, une IP statique et les règles de pare-feu ; son état
peut contenir des données sensibles et ne doit pas être versionné (`.gitignore`). Le provider est verrouillé
(`.terraform.lock.hcl`). Les secrets ne passent ni par Terraform ni par `user_data`.
