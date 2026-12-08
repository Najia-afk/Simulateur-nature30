# Infrastructure AWS (Lightsail)

Terraform crée une instance Ubuntu 24.04 (par défaut `small_3_0`, 2 Go), une IP statique et le pare-feu :
SSH depuis vos CIDR uniquement, HTTP 80 (redirection) et HTTPS 443. Au premier démarrage, `bootstrap.sh`
(passé en `user_data`, sans secret) installe Docker Engine, Compose, un swap de 2 Go (pic de la JVM Keycloak)
et les mises à jour de sécurité automatiques. Ensuite, tout se fait avec `docker compose` : voir le
[README racine](../README.md).

```text
terraform init
terraform apply -var 'ssh_allowed_cidrs=["203.0.113.7/32"]' -var key_pair_name=<cle-ssh-lightsail>
terraform output
```

Variables (valeurs par défaut entre parenthèses) : `aws_region` (`eu-central-1`), `availability_zone`
(`eu-central-1a`), `instance_name` (`nature30`), `blueprint_id` (`ubuntu_24_04`), `bundle_id` (`small_3_0`,
liste : `aws lightsail get-bundles`), `key_pair_name` (`default`), `ssh_allowed_cidrs` (obligatoire, refuse `/0`).
Sorties : `public_ipv4`, `ssh_command`, `sslip_host` (nom DNS gratuit pointant sur l'IP, utilisable comme
`PUBLIC_HOST`).

Prérequis : compte AWS avec droits Lightsail, paire de clés SSH Lightsail existante, identifiants AWS fournis
par la chaîne habituelle du provider (jamais dans le code). Configuration vérifiée avec `terraform validate` et
`terraform fmt -check` (Terraform 1.17, provider `hashicorp/aws` 6.75, verrouillé dans `.terraform.lock.hcl`) ;
aucun `apply` n'a été exécuté.

L'état Terraform peut contenir des données sensibles : ne pas le versionner (`.gitignore`), le garder chiffré
avec accès restreint ou dans un backend distant protégé. Terraform ne sauvegarde pas les données de la VM :
`docker compose exec -T postgres pg_dumpall -U postgres` vers un stockage chiffré hors instance, puis test
de restauration. Un `terraform destroy` ou un remplacement d'instance perd les volumes Docker et libère l'IP.
