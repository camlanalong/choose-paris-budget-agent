#!/usr/bin/env bash
# ============================================================================
# Création du Bedrock Agent via AWS CLI
# (aws-cdk-lib n'a pas encore de construct L2 stable pour Bedrock Agents)
#
# Usage : ./scripts/create_bedrock_agent.sh
# Prérequis : cdk deploy terminé (Lambda + rôle Bedrock créés)
# ============================================================================
set -euo pipefail

ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
REGION=$(aws configure get region || echo "eu-west-1")
AGENT_NAME="choose-paris-budget-advisor"
FOUNDATION_MODEL="anthropic.claude-3-sonnet-20240229-v1:0"
ROLE_ARN="arn:aws:iam::${ACCOUNT_ID}:role/choose-paris-bedrock-agent-role"
LAMBDA_ARN="arn:aws:lambda:${REGION}:${ACCOUNT_ID}:function:choose-paris-action-group"
BUCKET="choose-paris-budget-agent-${ACCOUNT_ID}"

INSTRUCTION=$(cat <<'EOF'
Tu es un conseiller expert en arbitrage budgétaire pour Choose Paris Region.

RÈGLES :
1. Toute recommandation DOIT être justifiée par les 4 facteurs : valeur unitaire, momentum, sensibilité événementielle, résilience COVID. Cite les valeurs numériques.
2. Si nb_secret_stat >= 3, signale "Confiance FAIBLE" explicitement.
3. Rappelle TOUJOURS que le score est un proxy corrélationnel, pas une causalité prouvée.
4. Si momentum > 0.7, signale le rendement décroissant.
5. Ne donne JAMAIS une recommandation sans montrer les données.
6. Ne recommande pas d'action sur un marché is_residuel=true.
7. Formate avec tableaux et listes. Chiffres à 2 décimales.
EOF
)

echo "=== Création de l'agent Bedrock : ${AGENT_NAME} ==="

# 1. Créer l'agent
AGENT_ID=$(aws bedrock-agent create-agent \
    --agent-name "${AGENT_NAME}" \
    --foundation-model "${FOUNDATION_MODEL}" \
    --agent-resource-role-arn "${ROLE_ARN}" \
    --instruction "${INSTRUCTION}" \
    --idle-session-ttl-in-seconds 300 \
    --query 'agent.agentId' \
    --output text)

echo "Agent créé : ${AGENT_ID}"

# 2. Créer l'action group
echo "=== Création de l'action group ==="
aws bedrock-agent create-agent-action-group \
    --agent-id "${AGENT_ID}" \
    --agent-version "DRAFT" \
    --action-group-name "budget-arbitrage-actions" \
    --description "Actions d'interrogation du score de valeur incrémentale" \
    --action-group-executor "lambda={\"lambdaArn\":\"${LAMBDA_ARN}\"}" \
    --api-schema "s3={\"s3BucketName\":\"${BUCKET}\",\"s3ObjectKey\":\"bedrock/openapi_schema.json\"}"

echo "Action group créé."

# 3. Préparer l'agent
echo "=== Préparation de l'agent ==="
aws bedrock-agent prepare-agent --agent-id "${AGENT_ID}"

echo ""
echo "=== TERMINÉ ==="
echo "Agent ID : ${AGENT_ID}"
echo "Testez via : aws bedrock-agent-runtime invoke-agent --agent-id ${AGENT_ID} --agent-alias-id TSTALIASID --session-id test-1 --input-text 'Quel marché a le meilleur potentiel ?'"
