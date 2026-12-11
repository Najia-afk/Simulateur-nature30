# Guide utilisateur

Ce guide décrit l'application telle qu'elle fonctionne, écran par écran, pour chaque rôle. Les règles de calcul
exactes sont dans [SPECIFICATIONS.md](../SPECIFICATIONS.md).

## 1. Vocabulaire

| Terme | Sens |
|---|---|
| **Référence** | Projection mensuelle d'un département sans aucun scénario : somme des coûts employeur de ses membres, identique sur les 24 mois de l'horizon. Ce n'est ni un réalisé ni un budget voté. |
| **Coût employeur mensuel** | Salaire annuel brut à 100 % (13e salaire lissé) ÷ 12 × taux d'activité (ETP) × 1,20 (forfait illustratif de charges patronales). |
| **Scénario** | Hypothèse datée portant sur une personne ou une équipe d'un département, avec un impact mensuel en CHF. |
| **Aperçu** | Comparaison, sans rien publier, entre la référence et un ou plusieurs scénarios. |
| **Publication** | Jeu officiel de projections de tous les départements, produit par la Finance à partir de scénarios approuvés. Chaque publication a un numéro de version ; l'historique est conservé. |
| **Nature 30 / hors nature 30** | Charges de personnel (inspirées du groupe 30 MCH2) / prestations externes. |

Montants en CHF : les calculs sont faits au centime, l'affichage est arrondi au franc avec le séparateur de
milliers suisse (`CHF 1’029’310`) ; l'unité figure dans l'en-tête des colonnes. Mois affichés en abrégé
(`janv. 2027`), dates au format `jj.mm.aaaa`. Les mois partiels sont calculés au prorata des jours calendaires.

## 2. Se connecter et se déconnecter

1. Ouvrir l'application et cliquer sur **Se connecter** : la page de connexion de l'organisation (Keycloak) s'ouvre.
2. Après connexion, le bandeau supérieur affiche votre nom, vos rôles et, pour un responsable, votre département.
3. **Déconnexion** ferme votre session dans l'application **et** dans le service de connexion : la prochaine
   personne devra ressaisir ses identifiants, même sur le même navigateur.

Une session expire après 30 minutes d'inactivité ; un jeton dure 15 minutes et est renouvelé par reconnexion.

## 3. La page « Rôles »

Accessible à tout compte connecté. Elle montre **vos droits effectifs** (tels que l'API les appliquera) et le
catalogue complet « qui peut quoi ». Si votre compte n'a aucun rôle métier, vous arrivez directement ici.

| Droit | Responsable | RH | Finance |
|---|---|---|---|
| Consulter projections et effectifs | son département | tous | tous |
| Voir les salaires et coûts individuels | son département | tous | tous |
| Créer et soumettre un scénario | son département | — | — |
| Approuver ou refuser | — | — | tous (jamais son propre scénario) |
| Publier | — | — | tous |
| Historique des publications | — | tous | tous |
| Importer un roster Golden | — | tous | — |

Les rôles sont attribués dans Keycloak par l'administration ; l'interface masque ce qui n'est pas permis, mais
c'est l'API qui refuse.

## 4. Vue d'ensemble (projections)

- Choisir un département (un responsable ne voit que le sien), puis **Afficher**.
- Trois indicateurs sur 24 mois : coût de référence, total combiné projeté, écart.
- La pastille indique ce que vous regardez : **Projection de référence** (aucune publication encore),
  **Publication · version N** (dernière publication) ou **Aperçu non publié**.
- Si les effectifs ont changé depuis la dernière publication (par exemple après un import RH), une pastille
  orange **« Référence modifiée depuis cette publication »** apparaît : les chiffres publiés restent affichés
  tels quels, et la Finance doit publier à nouveau pour les actualiser.
- « Charges par nature » ventile le total en nature 30 (dont salaires bruts 301 et charges patronales 305, à
  titre indicatif) et prestations externes. Le graphique et le tableau donnent le détail mois par mois.

### Panneau « Simulation »

Sous les indicateurs, le panneau **Simulation** permet d'explorer les scénarios sans rien soumettre ni publier :

- **Période analysée** : choisir le mois de début et de fin ; tous les indicateurs, le graphique et le tableau se
  limitent à cette fenêtre.
- **Courbes** : afficher ou masquer la référence, la dernière publication et la simulation (comme une légende
  de graphique interactif).
- **Scénarios à composer** : cocher les brouillons, scénarios soumis et approuvés du département (les scénarios
  périmés sont exclus). Les scénarios approuvés sont cochés par défaut. Si deux scénarios cochés portent sur
  la même personne, un avertissement de conflit s'affiche.
- **Indicateurs** : coût de référence et coût simulé sur la période, écart cumulé (en CHF et en %), **point
  d'équilibre** (premier mois où l'écart cumulé change de signe, par exemple lorsque les économies d'un départ
  compensent le coût d'une embauche), écart mensuel en régime (dernier mois, annualisé) et écart mensuel
  extrême.
- Deux graphiques empilés sur le même axe temporel complètent le panneau : **Écart du mois** (barres, vert =
  économie, rouge = surcoût) et **Écart cumulé** (ligne et aire colorée), avec le titre contextualisé (période,
  scénarios cochés), une phrase de lecture en clair (« Sur 24 mois, les 2 scénarios cochés réduisent les charges
  de CHF … (−1,34 %) ; en régime, économie de CHF … par mois »), la valeur de fin de période, le point d'équilibre
  nommé et, s'il n'est pas atteint, le mois où il le serait au rythme du dernier mois. Survoler un mois affiche
  les montants ; le tableau mensuel gagne les colonnes simulation, écart et cumul.

Cette simulation est locale, arrondie au franc et purement indicative : seuls l'**aperçu composé** (page
Scénarios) et la **publication** (page Publications), calculés au centime par le service avec contrôle des
conflits, font foi.

## 5. Effectifs

- Liste des personnes du département par équipe : matricule, fonction, âge, ETP, date de retraite, et pour les
  personnes autorisées salaire annuel brut et coût employeur mensuel.
- **Recherche** (nom, matricule, fonction), filtre **Départs à la retraite d'ici 24 mois**, pagination (25, 50 ou
  100 par page). Les totaux du département (personnes, ETP, coût, départs) sont toujours ceux du département
  entier, indépendamment des filtres.
- L'encart « départs à la retraite » rappelle que ces coûts **restent comptés** dans la référence tant qu'un
  scénario « Retraite » ne les retire pas. Pour un responsable, chaque départ propose **Créer le scénario**,
  qui préremplit le formulaire.

## 6. Responsable de département : créer et soumettre un scénario

**Scénarios → Nouveau** (ou depuis la page Effectifs).

| Type | Cible | À saisir | Effet mensuel |
|---|---|---|---|
| Recrutement | équipe | salaire mensuel brut à 100 % (13e inclus), ETP | + salaire × ETP × 1,20 |
| Retraite | personne | date de départ (**1er jour d'un mois**, par défaut le mois suivant les 65 ans) | − coût employeur de la personne jusqu'à la fin de l'horizon |
| Changement de taux | personne | nouvel ETP | ± coût proportionnel à la variation d'ETP |
| Ajustement salarial | personne ou équipe | pourcentage (−100 à +1000) | ± coût × % |
| Renfort temporaire | équipe | salaire mensuel, ETP, période | + salaire × ETP × 1,20 sur la période |
| Prestation externe | équipe | coût mensuel, période | + coût (hors nature 30, sans charges) |

Champs communs : intitulé, motif, département, début et fin d'effet (dans l'horizon de 24 mois). Limites :
salaires et coûts de 0 à 1 000 000 CHF, deux décimales, ETP de 0,01 à 1,00.

1. **Créer le brouillon et afficher l'aperçu** : le brouillon est enregistré, l'aperçu compare la référence et
   le scénario mois par mois. Rien n'est publié.
2. Depuis **Scénarios**, **Soumettre** puis confirmer : le scénario passe à l'état *soumis* et ne peut plus être
   modifié. Seul l'auteur peut soumettre son brouillon.
3. Suivre l'état : *brouillon → soumis → approuvé* ou *refusé* (avec le motif de la Finance). Un scénario refusé
   ou devenu périmé doit être recréé (pas de modification en place).

Un scénario devient **périmé** si les données sources de son département changent après sa création (import
RH, autre publication des effectifs) : la liste l'indique par une pastille « Périmé », l'aperçu et la décision
sont désactivés, et le bouton **Recréer** ouvre le formulaire prérempli (type, cible, date de début, intitulé ;
la date de fin et les hypothèses sont à ressaisir).

La liste des scénarios affiche pour chacun : type, cible, auteur, numéro, département, période, **impact total
en CHF sur l'horizon** (positif = charge supplémentaire), date de création et statut. Un scénario peut donc être
apprécié sans l'ouvrir ; « Détails » déplie le motif et les hypothèses.

## 7. Finance : décider, composer, publier

### Décider

Sur **Scénarios**, chaque scénario *soumis* propose **Approuver** ou **Refuser** (motif obligatoire au refus).
Une personne Finance ne décide jamais de son propre scénario. L'approbation est refusée si les sources ont
changé depuis la création du scénario.

### Composer et prévisualiser

Sur **Publication** :

1. Cocher les scénarios approuvés à inclure, **sur une ou plusieurs pages**, puis **Mettre à jour la sélection**.
   La sélection est conservée entre les pages et affichée en haut ; **Vider la sélection** la réinitialise.
2. **Prévisualiser la sélection** calcule la projection composée de **tous** les départements, sans rien écrire.
   **Prévisualiser la base seule** prépare une publication sans aucun scénario (retour à la référence).
3. Les conflits sont détectés : deux scénarios touchant la même personne le même mois (retraite, changement de
   taux, ajustement) ne peuvent pas être publiés ensemble ; la page les désigne.

### Publier

La page de confirmation affiche d'abord un **résumé par département** (ETP de référence, référence, projection,
écart en CHF et en %) avec le total, puis le détail mensuel repliable. **Confirmer** publie une nouvelle version pour
tous les départements, de façon atomique : en cas d'erreur, la publication précédente est conservée. Rejouer
exactement la même sélection ne crée pas de nouvelle version. Si les données ont changé entre l'aperçu et la
confirmation, la publication est refusée et il faut prévisualiser à nouveau. Les scénarios approuvés devenus
périmés apparaissent grisés et ne peuvent pas être sélectionnés.

## 8. RH : effectifs, historique, import

- **Effectifs** de tous les départements, salaires compris.
- **Historique** : liste des publications (version, date, scénarios inclus).
- **Import d'un roster Golden** (hors interface, via l'API) : voir [Pipeline de données et import](./pipeline-donnees.md).
  Après un import, la référence des départements concernés est recalculée, les scénarios non publiés de ces
  départements deviennent périmés, et la Vue d'ensemble signale que la dernière publication est antérieure au
  changement jusqu'à la prochaine publication.

## 9. Administrateur de la démo : « Voir en tant que »

Disponible uniquement si `DEMO_MODE=true`. L'administrateur n'a aucun accès aux données ; le sélecteur du bandeau
lui permet de prendre l'identité d'un compte de démonstration avec les droits exacts de ce compte. Un bandeau
jaune rappelle la simulation ; **Revenir à l'administrateur** la termine. Chaque bascule et chaque retour sont
journalisés dans l'audit sous l'identité de l'administrateur. Cette fonction n'est pas destinée à des données
réelles.

## 10. Messages fréquents

| Message | Signification | Que faire |
|---|---|---|
| « Votre rôle … ne permet pas de … » | droit absent | demander le rôle à l'administration Keycloak |
| « Les sources de ce scénario ont changé » | scénario périmé | recréer le scénario |
| « Les scénarios se chevauchent sur une même personne et un même mois » | conflit | retirer l'un des deux de la sélection |
| « Les données ou la sélection ont changé depuis l'aperçu » | course entre aperçu et confirmation | prévisualiser à nouveau |
| « Référence modifiée depuis cette publication » | effectifs importés après la publication | la Finance publie à nouveau |
| « Le résultat de l'action est incertain » | erreur réseau pendant une écriture | vérifier la liste avant de réessayer, pour éviter un doublon |
