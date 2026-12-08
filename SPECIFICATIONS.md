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

Société « Helvetia Horizon » : trois départements (Finance, RH, IT), 3 équipes et 19 collaborateurs chacun,
24 mois en CHF à partir de `DEMO_START` (défaut `2027-01`). Calcul décimal, prorata des jours calendaires,
arrondi au centime `ROUND_HALF_UP`. Référence mensuelle constante (somme des coûts mensuels).

## Rôles

| Action | Responsable | RH | Finance | Autre |
|---|---|---|---|---|
| Voir projections, cibles, scénarios | Son département | Tous | Tous | Refusé |
| Créer et soumettre un scénario | Son département (soumission par l'auteur) | Non | Non | Refusé |
| Approuver ou refuser | Non | Non | Oui, sauf son propre scénario | Refusé |
| Publier une sélection | Non | Non | Oui | Refusé |
| Historique des publications (API) | Non | Oui | Oui | Refusé |

Les rôles peuvent se cumuler. L'API vérifie identité, rôles, département et état ; l'interface masque ou
désactive certaines actions interdites mais ne constitue jamais la barrière.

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
même mois sont incompatibles. Le « salaire mensuel » est multiplié par l'ETP : à interpréter comme salaire
à 100 %, hypothèse à valider avec le métier.

## Parcours

1. **Créer** : le responsable enregistre un brouillon, puis consulte l'aperçu (base courante, un seul scénario).
2. **Soumettre** : l'auteur confirme ; transition `draft → submitted`.
3. **Décider** : une personne Finance autre que l'auteur approuve ou refuse (motif obligatoire au refus) ;
   l'approbation est refusée si les sources ont changé.
4. **Publier** : la Finance choisit des scénarios approuvés **d'une même page** ou explicitement la base seule,
   confirme ; la sélection remplace le jeu publié pour tous les départements (atomique). Un rejeu identique
   ne crée pas de nouvelle version.
5. **Consulter** : tableau, graphique et totaux (référence, nature 30, externe, total).

En cas de résultat incertain (erreur réseau), vérifier la liste avant de réessayer : une nouvelle création peut
dupliquer un brouillon.

## Vérifications effectuées (8 décembre 2026)

| Vérification | Résultat |
|---|---|
| Tests unitaires API et front | 119 réussis sur `python:3.15-alpine` |
| Parcours réel sur la pile Docker (Caddy, Keycloak, PostgreSQL) | Connexion OIDC des 5 comptes, isolation par département, création → soumission → approbation → publication, redémarrage avec conservation des données : réussis |
| Démarrage à froid, volumes vides | Pile saine en environ 2 minutes |
| Mémoire au repos | ≈ 1,1 Go pour les cinq services |
| Non vérifié | Déploiement réel sur AWS, charge, restauration de sauvegarde, parcours navigateur manuel |

## Limites connues

- Pas de modification, abandon ou resoumission d'un brouillon ou d'un refus.
- Sélection de publication limitée à une page ; la page de confirmation n'affiche pas département, période ni
  impact combiné.
- Pas d'ETP projeté, de réalisé, de budget réel ni de détail par personne.
- Si un mois de référence manque, l'aperçu peut afficher un impact nul alors que la publication est refusée.
- Limites numériques, coefficient et règles de conflit codés dans l'API (non configurables).
