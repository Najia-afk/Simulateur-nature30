# Nature 30 — spécifications fonctionnelles

> Décrit le fonctionnement du code au 8 décembre 2026. Scénarios, personnes et montants sont fictifs ; ce n'est
> ni de la paie, ni un budget voté, ni une validation métier par une DRH.

## Vocabulaire

| Terme | Sens dans la démo |
|---|---|
| Référence | Projection sans scénario, fondée sur les coûts mensuels fictifs (ni réalisé, ni budget voté). |
| Aperçu | Comparaison d'un scénario enregistré avec la référence courante ; ne publie rien. |
| Écart | Projection combinée moins référence, par mois ou sur la période. |
| Nature 30 | Charges de personnel inspirées du MCH2. |
| Hors nature 30 | Impact des prestations externes (pas de budget externe de référence). |
| Publication | Nouvelle version globale des projections de tous les départements, à partir de scénarios approuvés choisis explicitement. |

Société « Helvetia Horizon » : trois départements (Finance 12, RH 20 et IT 17 personnes, soit 49 personnes en
11 équipes), 24 mois en CHF à partir de `DEMO_START` (défaut `2027-01`). Chaque personne a un matricule
(`N30-0101`…), une fonction, une date de naissance (donc un âge), une date d'embauche, un ETP et un salaire annuel
brut à 100 % sur 13 mensualités (`api/roster.py`, déterministe). Calcul décimal, prorata des jours calendaires,
arrondi au centime `ROUND_HALF_UP`.

**Convention de coût.** Coût employeur mensuel = salaire annuel brut ÷ 12 (le 13e salaire est lissé sur l'année)
× ETP × 1,20 (coefficient fictif de charges patronales : AVS/AI/APG, AC, LPP, LAA, allocations). Le « salaire
mensuel » saisi pour un recrutement est le salaire brut mensuel lissé à 100 %, 13e inclus. La référence mensuelle
d'un département est la somme de ces coûts ; elle est constante sur 24 mois (pas d'annuités ni d'indexation) et
**ne retire pas** les départs à la retraite prévisibles : un scénario « Retraite » les traite, et la page Effectifs
chiffre ce qui reste compté.

**Retraite.** Âge de référence unique de 65 ans, départ le 1er jour du mois suivant l'anniversaire. La transition
AVS 21 pour les femmes nées en 1961-1963 est ignorée (simplification de démo).

## Rôles

| Action | Responsable | RH | Finance | Autre |
|---|---|---|---|---|
| Voir projections, effectifs, scénarios | Son département | Tous | Tous | Refusé |
| Voir salaires et coûts individuels | Son département | Tous | Tous | Refusé |
| Créer et soumettre un scénario | Son département (soumission par l'auteur) | Non | Non | Refusé |
| Approuver ou refuser | Non | Non | Oui, sauf son propre scénario | Refusé |
| Publier une sélection | Non | Non | Oui | Refusé |
| Historique des publications | Non | Oui | Oui | Refusé |

Les rôles peuvent se cumuler. Le catalogue des droits est la source unique (`api/permissions.py`) : l'API
l'applique à chaque requête et l'expose en lecture seule (`GET /api/v1/roles`, `GET /api/v1/me`) ; la page « Rôles »
l'affiche et le menu en découle. L'interface masque les actions interdites mais ne constitue jamais la barrière.
Les droits sont attribués dans Keycloak, pas dans l'application.

Un responsable voit les salaires de son département : l'aperçu d'un scénario sur une personne en révèle de toute
façon le coût exact. Le rôle **administrateur** (démo uniquement) n'a aucun accès métier par lui-même ; il peut
simuler un des comptes de démonstration (« Voir en tant que »), ce qui est journalisé et désactivable
(`DEMO_MODE=false`).

## Scénarios

Tous demandent un intitulé, un motif, un département, une cible et une période incluse dans l'horizon.

| Cas | Cible | Champs | Impact mensuel avant prorata | Imputation |
|---|---|---|---|---|
| Recrutement | Équipe | Salaire mensuel, ETP | Arrondi(salaire × ETP × 1,20) | Nature 30 |
| Retraite | Personne | Date d'effet (fin = fin d'horizon) | Retrait du coût existant | Nature 30 |
| Changement de taux | Personne | ETP final | Arrondi(coût × (ETP final − ETP) / ETP) | Nature 30 |
| Ajustement salarial | Personne ou équipe | Pourcentage (−100 à 1000) | Somme des arrondis(coût × % / 100) | Nature 30 |
| Renfort temporaire | Équipe | Salaire mensuel, ETP | Arrondi(salaire × ETP × 1,20) | Nature 30 |
| Prestation externe | Équipe | Coût mensuel | Coût saisi | Hors nature 30 |

Limites : salaire et coût de 0 à 1 000 000 CHF, deux décimales ; ETP de 0,01 à 1,00 ; coefficient de charges
fixe de 1,20 (fictif, non configurable). Retraite, changement de taux et ajustement touchant la même personne le
même mois sont incompatibles.

## Parcours

1. **Créer** : le responsable enregistre un brouillon, puis consulte l'aperçu (base courante, un seul scénario).
2. **Soumettre** : l'auteur confirme ; transition `draft → submitted`.
3. **Décider** : une personne Finance autre que l'auteur approuve ou refuse (motif obligatoire au refus) ;
   l'approbation est refusée si les sources ont changé.
4. **Publier** : la Finance choisit des scénarios approuvés **d'une même page** ou explicitement la base seule,
   confirme ; la sélection remplace le jeu publié pour tous les départements (atomique). Un rejeu identique
   ne crée pas de nouvelle version. La page « Historique » liste les publications et leurs scénarios (RH et Finance).
5. **Consulter** : tableau, graphique et totaux (référence, nature 30 dont salaires bruts compte 301 et charges
   patronales compte 305 à titre indicatif, externe, total) ; page « Effectifs » : personnes, ETP, retraites à
   venir avec lien « Créer le scénario » pour un responsable, recherche et filtre des départs à 24 mois.

En cas de résultat incertain (erreur réseau), vérifier la liste avant de réessayer : une nouvelle création peut
dupliquer un brouillon.

## Vérifications effectuées (8 décembre 2026)

| Vérification | Résultat |
|---|---|
| Tests unitaires API et front | 143 réussis sur `python:3.15-alpine`, sans avertissement |
| Parcours réel sur la pile Docker (Caddy, Keycloak, PostgreSQL) | Connexion OIDC des 6 comptes, droits par rôle et par département, bascule de compte de l'administrateur, création → soumission → approbation → publication, redémarrage avec conservation des données : réussis |
| Revue par personas simulés (architecte data, UX, analyste métier, contrôleur de gestion, sécurité) | Notes 7, 7/7, 6, 6,5 et 7 sur 10 ; constats traités ou listés ci-dessous. Ce ne sont pas des validations par des personnes réelles |
| Démarrage à froid, volumes vides | Pile saine en environ 2 minutes |
| Mémoire au repos | ≈ 1,1 Go pour les services permanents |
| Non vérifié | Déploiement réel sur AWS, charge, restauration de sauvegarde, parcours navigateur manuel |

## Limites connues

- Pas de modification, abandon ou resoumission d'un brouillon ou d'un refus.
- Sélection de publication limitée à une page ; la page de confirmation n'affiche pas l'impact combiné.
- Référence constante : pas d'annuités, d'indexation, d'ETP projeté, de réalisé ni de budget voté ; les départs
  à 65 ans ne sont retirés que par scénario. Pas de ventilation MCH2 au-delà de l'indication 301 / 305.
- Pas de lien explicite entre un départ et son remplacement, pas d'export, pas de notifications.
- Si un mois de référence manque, l'aperçu peut afficher un impact nul alors que la publication est refusée.
- Limites numériques, coefficient et règles de conflit codés dans l'API (non configurables).
