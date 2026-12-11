# Documentation Nature 30

Nature 30 est un simulateur open source (Apache-2.0) de charges de personnel inspiré du groupe 30 du plan
comptable harmonisé suisse MCH2. Il permet à des responsables de construire des scénarios d'effectifs
(recrutement, retraite, changement de taux, ajustement salarial, renfort, prestation externe), à la Finance de
les approuver et de publier une projection composée, et aux RH de suivre les effectifs et d'importer un
roster validé. **Toutes les données livrées sont fictives.**

| Vous êtes… | Commencez par |
|---|---|
| Une personne qui veut essayer le produit en 10 minutes | [Installation](./installation.md) puis [Guide utilisateur](./guide-utilisateur.md) |
| Responsable de département, Finance ou RH | [Guide utilisateur](./guide-utilisateur.md) |
| Administratrice ou administrateur système | [Configuration](./configuration.md), [Exploitation](./exploitation.md) |
| Ingénieur·e données | [Pipeline de données et import](./pipeline-donnees.md) |
| Développeur·euse, intégrateur·rice | [Contrat de l'API](../api/README.md), [Front](../web/README.md), [Architecture](../ARCHITECTURE.md), [Contribuer](../CONTRIBUTING.md) |
| Décideur·euse, juriste, auditeur·rice | [Règles métier](../SPECIFICATIONS.md), [Architecture, sécurité et cadre juridique](../ARCHITECTURE.md), [Limites et feuille de route](./limites-et-feuille-de-route.md) |

## Table des matières

1. [Installation](./installation.md) — prérequis, démarrage local, déploiement sur une VM, mise à jour, désinstallation.
2. [Guide utilisateur](./guide-utilisateur.md) — vocabulaire, parcours par rôle, six types de scénarios, publication, effectifs.
3. [Configuration](./configuration.md) — variables `.env`, mode démo, Keycloak (comptes, rôles, département), ce qui est codé en dur.
4. [Exploitation](./exploitation.md) — santé, journaux, sauvegarde et restauration, migrations, incidents courants.
5. [Pipeline de données et import](./pipeline-donnees.md) — profils ELT, contrats Silver/Golden, import gouverné dans l'application.
6. [Limites et feuille de route](./limites-et-feuille-de-route.md) — ce que le produit ne fait pas et ce qui est prévu.
7. Références : [SPECIFICATIONS.md](../SPECIFICATIONS.md) (règles de calcul et de workflow), [ARCHITECTURE.md](../ARCHITECTURE.md),
   [api/README.md](../api/README.md), [web/README.md](../web/README.md), [infra/README.md](../infra/README.md),
   [SECURITY.md](../SECURITY.md), [CONTRIBUTING.md](../CONTRIBUTING.md), [CHANGELOG.md](../CHANGELOG.md).

## Ce que Nature 30 n'est pas

- Ni un logiciel de paie, ni une comptabilité certifiée MCH2 : les comptes 301/305 sont indicatifs.
- Ni un budget voté : la « référence » est une projection constante construite à partir des effectifs.
- Ni une solution conforme « clé en main » à la nLPD ou à une loi cantonale : le cadre est documenté, la
  conformité d'un déploiement réel relève de l'organisation qui l'exploite.
