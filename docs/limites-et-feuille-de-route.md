# Limites et feuille de route

État au 11 décembre 2026, issu d'une revue produit complète (métier suisse, architecture, données, exactitude,
sécurité, accessibilité, open source, exploitation). Verdict : **prêt pour une démonstration crédible** avec des
données synthétiques ; pas encore prêt pour un pilote avec des données réelles.

## Ce que le produit fait bien

- Calculs vérifiés indépendamment (références, prorata, arrondis, retraites, empilement, conflits, rejeu).
- Droits appliqués par l'API à chaque requête, par rôle et par département ; publication atomique et sérialisée.
- Sécurité de base solide : OIDC + PKCE, jetons RS256, CSRF partout, CSP stricte, sessions côté serveur,
  déconnexion de bout en bout, un seul port public, bases non exposées, rôles PostgreSQL séparés.
- Accessibilité de base : sémantique, libellés, navigation clavier, lien d'évitement, graphique avec texte
  alternatif, mise en page jusqu'à 375 px.
- Chaîne de données isolée et auditable, import gouverné et idempotent, provenance conservée.

## Limites actuelles

### Métier et adaptation suisse

- Une seule organisation fictive ; coefficient de charges (1,20), âge de référence (65), horizon (24 mois),
  plafonds, libellés et nom de l'organisation sont codés en dur.
- Référence constante : pas d'annuités, d'indexation, d'ETP projeté, de réalisé ni de budget voté ; les départs à
  la retraite ne sont retirés que par scénario ; transition AVS 21 (femmes nées 1961–1963) ignorée.
- Ventilation MCH2 limitée à l'indication 301/305 ; pas d'export (CSV/Excel) ni de notification.
- Interface en français uniquement ; allemand et italien non disponibles ; romanche : décision de produit
  (non requis légalement pour un outil cantonal, communal ou privé).

### Données

- Pas de source réelle : la configuration démo n'accepte que les fixtures livrées ; le chemin générique
  produit un schéma que l'application ne sait pas importer.
- Pas de suppression ni de retour arrière d'un import ; pas de planification, de fraîcheur ni de relance.
- Création de départements et d'équipes impossible sans modifier le jeu initial.

### Protection des données et exploitation

- Pas de durée de conservation, de purge, d'anonymisation, de journal des lectures ni de procédure d'incident
  (à définir par l'organisation avant toute donnée réelle).
- Sauvegarde manuelle ; pas de haute disponibilité ; images référencées par tag (pas par empreinte).
- Mode démo (« Voir en tant que », *password grant*) réservé aux données fictives.

## Feuille de route proposée (par ordre de dépendance)

1. **Profil d'organisation** (YAML validé) : nom, devise et format, horizon, coefficients de charges par année,
   règle d'âge de référence (dont AVS 21), périodes de salaire (12/13), plafonds, motif de matricule ; exposé par
   `GET /api/v1/profile` ; empreinte du profil conservée dans chaque publication.
2. **Un seul schéma Golden** partagé par le chemin générique et l'import ; configuration de source pilotée par
   les données (emplacement, type, correspondance) avec la même validation d'identifiants ; test de bout en bout
   depuis une source PostgreSQL.
3. **Découpage de `api/app.py`** en Blueprints (`scenarios`, `reconciliations`, `roster`, `identity`) avec des
   modules propriétaires (`baseline.py` existe déjà) ; une seule définition des règles de paramètres de scénario
   (aujourd'hui dupliquées dans l'API, le front, le JavaScript et le gabarit).
4. **Internationalisation** : extraction des chaînes (Babel), `ui_locales` vers Keycloak, catalogues DE/IT.
5. **Durcissement** : images épinglées par empreinte, `pip --require-hashes`, `cap_drop`/`no-new-privileges`/
   `read_only` pour les services applicatifs, import du realm en one-shot.
6. **Cycle de vie des données** : conservation et purge, instantané avant import (retour arrière), sauvegarde
   automatisée et exercice de restauration, journal des lectures, exports.
7. **Exploitation** : indicateurs et journaux structurés, « restaurer la publication N », tests de charge
   au-delà de 349 personnes avec des objectifs de latence mesurés.

## Décisions à prendre par le propriétaire du produit

- Première source réelle, base légale, durées de conservation (bloquant pour tout pilote).
- Langues cibles de l'interface et de la documentation.
- Périmètre du profil d'organisation (quelles règles deviennent des données).
- Avenir du mode démo dans une version pilote.
