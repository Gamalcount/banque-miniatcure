# banque-miniature

Une petite application bancaire pour apprendre Kubernetes. Elle est faite pour être lue, construite et déployée en formation. Elle ne sert à rien d'autre.

Une seule image, deux rôles :

| Rôle | Ce qu'il fait | Variable |
|---|---|---|
| `ecrans` | Sert une page web. On y saisit des opérations et on y lit le dernier rapport du batch. | `ROLE=ecrans` |
| `batch` | Toutes les 30 secondes, passe les opérations saisies à l'état `traitee` et écrit un rapport. | `ROLE=batch` |

Les deux rôles utilisent la même base SQL Server et le même dossier partagé.

```
navigateur --> ecrans --+--> SQL Server, table operations <--+-- batch --> bouchon (facultatif)
                        |                                    |
                        +--> dossier partagé /partage <------+
                             saisies.log   (écrit par ecrans, compté par batch)
                             rapport.txt   (écrit par batch, affiché par ecrans)
```

## Ce que contient le dépôt

```
app/banque.py          le code, un seul fichier Python
app/requirements.txt   la seule dépendance : pymssql
Dockerfile             l'image, la même pour les deux rôles
chart/                 le chart Helm : un Deployment et un Service par release
chart/values-ci.yaml   valeurs du pays ci
chart/values-bf.yaml   valeurs du pays bf
chart/values-sn.yaml   valeurs du pays sn
```

## L'application

### Adresses

| Adresse | Rôle | Réponse |
|---|---|---|
| `GET /` | `ecrans` | La page : formulaire, 10 dernières opérations, dernier rapport du batch. |
| `POST /operations` | `ecrans` | Enregistre une opération (`compte`, `montant`), puis renvoie vers `/`. |
| `GET /vivant` | les deux | `200` dès que le programme tourne. Pour les sondes de démarrage et de vie. |
| `GET /pret` | les deux | `200` si la base répond, `503` sinon. Pour la sonde de disponibilité. |
| `GET /rapport` | les deux | Le dernier rapport du batch, en texte. |

### Variables d'environnement

| Variable | Défaut | Rôle |
|---|---|---|
| `ROLE` | `ecrans` | `ecrans` ou `batch`. |
| `PAYS` | `ci` | Affiché dans la page et dans le rapport. |
| `VERSION` | `dev` | Affichée dans la page et dans les journaux. |
| `PORT` | `8080` | Port d'écoute. |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASSWORD` | `mssql`, `1433`, `banque`, `sa`, vide | Connexion à SQL Server. |
| `DOSSIER_PARTAGE` | `/partage` | Dossier commun aux deux rôles. |
| `INTERVALLE_BATCH` | `30` | Secondes entre deux passages du batch. |
| `BOUCHON_URL` | vide | Si elle est remplie, le batch y envoie un message après chaque passage qui a traité au moins une opération. |

L'application crée la table `operations` au démarrage si elle n'existe pas. Elle ne crée pas la base : la base doit exister.

Lancé avec l'argument `--une-fois`, le rôle `batch` fait un seul passage puis s'arrête. C'est la forme utile pour un Job ou un CronJob.

L'application écrit ses journaux sur la sortie standard, une ligne par événement.

À l'arrêt du pod, elle reçoit le signal `SIGTERM`. Elle finit le passage en cours, écrit `arret demande, fin du programme`, puis s'arrête.

## Construire l'image

Le contexte de construction est la racine du dépôt.

```bash
docker build -t banque-miniature:mini-1 --build-arg VERSION=mini-1 .
```

L'image tourne sous l'utilisateur 10001, sans droits d'administrateur. Elle écoute sur le port 8080.

Les versions suivent les étiquettes git `mini-<n>` : `mini-1`, `mini-2`, etc. Une étiquette publiée ne se réécrit jamais.

## Déployer avec Helm

Le chart déploie un rôle par release. Pour l'application complète, on installe deux releases du même chart, avec la même étiquette d'image.

### Ce qui doit exister avant

| Objet | Nom par défaut | Contenu |
|---|---|---|
| Une base SQL Server joignable | | Une base vide, par exemple `banque`. |
| Un Secret | `mini-db` | Les clés `host`, `port`, `database`, `username`, `password`. |
| Un PersistentVolumeClaim | `mini-partage` | En accès `ReadWriteMany` si les pods sont sur plusieurs nœuds. |

Le Secret se crée par une commande. Il n'est jamais écrit dans un fichier du dépôt. Remplacez les valeurs entre chevrons.

```bash
kubectl -n <namespace> create secret generic mini-db --from-literal=host=mssql --from-literal=port=1433 --from-literal=database=banque --from-literal=username=<utilisateur> --from-literal=password=<mot-de-passe>
```

### Installer les écrans

```bash
helm -n <namespace> install mini-ecrans chart -f chart/values-ci.yaml --set role=ecrans --set image.repository=<registre>/banque-miniature --set image.tag=mini-1
```

### Installer le batch

```bash
helm -n <namespace> install mini-batch chart -f chart/values-ci.yaml --set role=batch --set image.repository=<registre>/banque-miniature --set image.tag=mini-1
```

### Ouvrir la page

```bash
kubectl -n <namespace> port-forward svc/mini-ecrans 8080:80
```

Puis ouvrez `http://localhost:8080`. Saisissez une opération. Trente secondes plus tard, rechargez la page : l'opération est `traitee` et le rapport du batch a changé.

### Valeurs du chart

| Valeur | Défaut | Rôle |
|---|---|---|
| `role` | `ecrans` | `ecrans` ou `batch`. Toute autre valeur est refusée. |
| `pays` | `ci` | Passé à l'application. |
| `image.repository` | `banque-miniature` | Chemin de l'image dans votre registre. |
| `image.tag` | la version du chart, `mini-1` | Étiquette de l'image. |
| `imagePullSecrets` | vide | Secrets de tirage, si le registre est privé. |
| `replicaCount` | `1` | Nombre de pods. Le batch reste à 1. |
| `service.port` | `80` | Port du Service. Il vise le port 8080 du conteneur. |
| `base.secret` | `mini-db` | Nom du Secret de connexion à la base. |
| `partage.pvc` | `mini-partage` | Nom du PersistentVolumeClaim partagé. |
| `partage.chemin` | `/partage` | Où le volume est monté. |
| `batch.intervalleSecondes` | `30` | Secondes entre deux passages. |
| `bouchon.url` | vide | Adresse de notification du batch. |
| `nodeSelector` | vide | Étiquettes de nœud exigées. Les fichiers par pays demandent `workload: mini`. |
| `resources` | 50m et 64Mi réservés, 256Mi au plus | Ressources du conteneur. |

Le rôle `ecrans` se met à jour pod par pod (`RollingUpdate`). Le rôle `batch` s'arrête avant de redémarrer (`Recreate`) : deux batchs ne tournent jamais en même temps.

### Mettre à jour, revenir en arrière

```bash
helm -n <namespace> upgrade mini-ecrans chart -f chart/values-ci.yaml --set role=ecrans --set image.repository=<registre>/banque-miniature --set image.tag=mini-2
```

```bash
helm -n <namespace> history mini-ecrans
```

```bash
helm -n <namespace> rollback mini-ecrans 1
```

## Limites

- Pas d'authentification, pas de chiffrement : ne l'exposez pas sur Internet.
- Les montants sont des entiers, sans devise.
- Une seule table, aucun historique.
