# Journal des versions

Format inspiré de [Keep a Changelog](https://keepachangelog.com/fr/1.1.0/). Les dates sont celles des commits.

## [Non publié]

### Ajouté
- Documentation utilisateur et opérateur sous `docs/` (installation, guide utilisateur, configuration,
  exploitation, pipeline de données, limites et feuille de route) ; ce journal.
- Liste des scénarios : période, **impact total CHF**, date de création, numéro ; pastille **Périmé** et bouton
  **Recréer** (formulaire prérempli) à la place d'une page d'erreur ; `impact_total` et `stale` dans l'API.
- Publication : impact par scénario approuvé, scénarios périmés grisés, **résumé par département** (référence,
  projection, écart CHF et %) en tête de la confirmation, détail mensuel repliable.
- Tableau de bord : axe du graphique resserré sur les valeurs, repères d'année, moyenne mensuelle, écart en %,
  total en pied de tableau, infobulles MCH2 (nature 30, 301, 305).
- Effectifs : tri par en-tête de colonne (page affichée) avec `aria-sort`.
- Message explicite après expiration de session ; `ui_locales=fr` transmis à Keycloak.
- Tableau de bord : panneau **Simulation** interactif — période analysée, courbes activables (référence,
  publication, simulation), scénarios du département à cocher (conflits de personne signalés), indicateurs sur
  la période (référence, simulé, écart cumulé CHF et %, **point d'équilibre**, écart en régime annualisé, écart
  extrême), graphiques **Écart du mois** (barres) et **Écart cumulé** (aire + ligne) sur le même axe temporel,
  chacun à sa propre échelle, avec titre contextualisé, phrase de lecture en clair, valeur de fin de période,
  point d'équilibre (ou son estimation hors période au rythme du dernier mois), info-bulle par mois, et colonnes
  simulation/écart/cumul dans le tableau mensuel. Calcul
  local et indicatif ; l'API expose les écarts mensuels (`impacts`) de chaque scénario.

### Modifié
- **Identité visuelle institutionnelle** issue d'une revue UX par personas : Helvetica/Arial, gris anthracite,
  accent rouge, angles droits, tableaux denses zébrés, en-tête sur une ligne ; suppression des slogans et
  sur-titres.
- Formats suisses : montants arrondis au franc avec séparateur de milliers « ’ » et unité en en-tête
  (`CHF 1’029’310`), mois abrégés (`janv. 2027`), dates `jj.mm.aaaa`, pourcentages signés à virgule
  (`-1,34 %`, filtre `pourcent`). Les calculs restent au centime.
- README : section « Aperçu » avec captures de la démonstration (`docs/images/`).
- Scénarios : aucun lien « Aperçu » pour un scénario périmé, quel que soit son statut (l'API refuse le recalcul).
- README recentré sur l'essentiel et renvoyant vers `docs/`.
- `scripts/smoke.py` : `publish_scenarios` suit le flux de publication actuel (sélection → aperçu → confirmation),
  ce qui rétablit `scripts/demo_data.py` et `SMOKE_WORKFLOW=1`.

### Supprimé
- Dossier `sprint/` (planification interne), remplacé par la documentation ci-dessus.

## 2026-12-11

### Ajouté
- Aperçu composé en lecture seule et sélection de scénarios **entre pages** pour la publication (Finance).
- Annuaire des effectifs paginé côté serveur (recherche, filtre retraite, 25/50/100 par page), utilisable au-delà
  de 300 personnes.
- Pipeline de données isolé (Python 3.14) : preuve générique Arrow/dbt/DuckDB (`elt`) et démonstration MDM
  RH/Finance Silver → Golden via ADBC (`elt-demo`).
- Import gouverné `POST /api/v1/roster/import` (RH, atomique, idempotent, audité) et `scripts/import_golden.py`.
- Recalcul de la référence des départements après un import (`baseline.refresh`), conservation du `source_hash`
  (migration `0005`), indicateur `publication.baseline_current` et pastille « Référence modifiée depuis cette
  publication ».
- Déconnexion de bout en bout (fin de session Keycloak, `id_token_hint`).
- Audit des bascules du mode démo sous l'identité de l'administrateur (`POST /api/v1/identity/simulations`).
- Sonde de disponibilité `GET /ready` (base de données) utilisée par Compose.
- Licence Apache-2.0, `NOTICE`, `SECURITY.md`, `CONTRIBUTING.md` ; intégration continue GitHub Actions.

### Corrigé
- Un import Golden rendait toute publication impossible (référence non recalculée).
- `docker compose up` échouait sur les installations existantes (`NATURE30_SILVER_PASSWORD` exigé hors profil).
- L'import documenté répondait 404 : Caddy transmet désormais `POST /api/v1/roster/import` depuis `ADMIN_ALLOWED_IPS`.
- Import en erreur 500 sur PostgreSQL après 100 lignes (séquences non alignées sur le jeu initial ; migration `0006`).
- Dépassement horizontal à 375 px ; retraite acceptée à une date autre que le 1er du mois ; publication sur base
  vide en erreur 500 ; manifeste du pipeline avec compteurs constants ; fichiers Golden illisibles par l'hôte Linux.

### Modifié
- Documentation suisse : cohortes AVS 21, composantes 2026 des charges employeur, sous-comptes MCH2 305,
  statut LIPAD/RIPAD, portée d'eCH-0059 et du romanche.

## 2026-12-08 (`e3d64a3`)

- Page « Rôles », sélecteur de compte de démonstration, roster réaliste de 49 personnes, corrections UX et
  sécurité issues d'une revue par personas.

## 2026-12 (`bfaef3c`)

- Première version : pile Docker Compose (Caddy, Keycloak, API et front Flask, PostgreSQL) sur Alpine /
  Python 3.15, six types de scénarios, workflow brouillon → soumis → décision → publication, Terraform Lightsail.
