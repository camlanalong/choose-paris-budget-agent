# Choose Paris Budget Agent — Déploiement CDK

Agent d'arbitrage budgétaire pour Choose Paris Region.
Infrastructure AWS : S3, Glue (Python Shell), Athena, Lambda, Bedrock Agent.

---

## Prérequis

- Python 3.9+
- AWS CLI configuré (`aws configure`)
- Node.js 18+ (requis par CDK CLI)
- AWS CDK CLI : `npm install -g aws-cdk`

---

## Déploiement — Ordre des commandes

```bash
# 1. Se placer dans le répertoire CDK
cd choose-paris-budget-agent/cdk/

# 2. Créer et activer l'environnement virtuel
python3 -m venv .venv
source .venv/bin/activate

# 3. Installer les dépendances CDK
pip install -r requirements.txt

# 4. Bootstrap CDK (une seule fois par compte/région)
#    Remplacer <ACCOUNT_ID> par votre ID de compte AWS
cdk bootstrap aws://<ACCOUNT_ID>/eu-west-1

# 5. Synthétiser le template CloudFormation (vérification)
cdk synth

# 6. Déployer la stack
cdk deploy --all --require-approval never
```

---

## Upload des données sources vers S3

Après le déploiement CDK, uploader les fichiers bruts :

```bash
# Depuis la racine du projet
chmod +x scripts/upload_raw_data.sh
./scripts/upload_raw_data.sh
```

Ou manuellement :

```bash
BUCKET="choose-paris-budget-agent-<ACCOUNT_ID>"

aws s3 cp "/Users/camlana/Downloads/Hackathon 2026/ATR_2014_2025_long.csv" \
    "s3://${BUCKET}/raw/ATR_2014_2025_long.csv"

aws s3 cp "/Users/camlana/Downloads/Hackathon 2026/evenements-publics-cibul.xlsx" \
    "s3://${BUCKET}/raw/evenements-publics-cibul.xlsx"
```

---

## Upload du script Glue

```bash
aws s3 cp glue/feature_engineering.py \
    "s3://${BUCKET}/glue-scripts/feature_engineering.py"
```

---

## Lancer le Glue Job

```bash
aws glue start-job-run --job-name choose-paris-glue-feature-engineering
```

---

## Vérifier la table Athena

```bash
aws athena start-query-execution \
    --query-string "SELECT * FROM choose_paris_db.market_scores LIMIT 10;" \
    --work-group choose-paris-wg
```

---

## Structure du projet

```
choose-paris-budget-agent/
├── cdk/
│   ├── app.py                        # Entry point CDK
│   ├── cdk.json                      # Config CDK
│   ├── requirements.txt              # Dépendances Python CDK
│   └── stacks/
│       └── infrastructure_stack.py   # Stack principale (S3, Glue, Athena, IAM)
├── glue/
│   └── feature_engineering.py        # Script Glue (à créer — prompt suivant)
├── lambda/
│   └── action_group/
│       └── handler.py                # Lambda Bedrock action group (à créer)
├── scripts/
│   └── upload_raw_data.sh            # Upload données vers S3
└── README.md
```

---

## Nettoyage

```bash
cd cdk/
cdk destroy --all
```

---

## Ressources provisionnées

| Ressource | Nom | Description |
|-----------|-----|-------------|
| S3 Bucket | `choose-paris-budget-agent-<account>` | Zones raw/, cleaned/, metadata/, athena-results/ |
| Glue Job | `choose-paris-glue-feature-engineering` | Python Shell 3.9, 1 DPU, timeout 30 min |
| Athena DB | `choose_paris_db` | Base de données pour les scores marchés |
| Athena WG | `choose-paris-wg` | Workgroup avec limite 100 Mo/requête |
| IAM Role | `choose-paris-glue-role` | Accès S3 raw (R) + cleaned (W) + Athena DDL |
| IAM Role | `choose-paris-lambda-role` | Accès Athena query + S3 cleaned (R) |
