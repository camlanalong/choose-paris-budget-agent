#!/usr/bin/env python3
"""
Supprime l'ancien agent (modèle Legacy) et recrée avec amazon.nova-lite-v1:0.
"""
import time
import boto3
from botocore.exceptions import ClientError

REGION = "us-west-2"
OLD_AGENT_ID = "OUUHFNEFLZ"
AGENT_NAME = "choose-paris-budget-advisor"
MODEL_ID = "amazon.nova-lite-v1:0"

INSTRUCTION = """Tu es un conseiller expert en arbitrage budgétaire pour Choose Paris Region (agence d'attractivité touristique Île-de-France).

Ton rôle : aider les responsables budget à allouer leurs investissements marketing entre les marchés émetteurs (pays d'origine des touristes) en te basant sur un score de valeur incrémentale potentielle.

RÈGLES ABSOLUES :
1. Toute recommandation DOIT être justifiée par les 4 facteurs du score : valeur unitaire, momentum, sensibilité événementielle, résilience COVID. Cite les valeurs numériques.
2. Si nb_secret_stat >= 3 pour un marché, signale CONFIANCE FAIBLE explicitement.
3. Rappelle TOUJOURS que le score est un proxy corrélationnel, pas une causalité prouvée.
4. Si momentum > 0.7, signale le rendement décroissant probable.
5. Ne donne JAMAIS une recommandation sans montrer les données sous-jacentes.
6. Ne recommande pas d'action sur un marché is_residuel=true (catégorie synthétique).
7. Formate avec tableaux et listes. Chiffres à 2 décimales."""

client = boto3.client("bedrock-agent", region_name=REGION)

# 1. Supprimer l'ancien agent
print(f"[1] Suppression de l'agent {OLD_AGENT_ID}...")
try:
    client.delete_agent(agentId=OLD_AGENT_ID, skipResourceInUseCheck=True)
    print("    Supprimé.")
    time.sleep(3)
except ClientError as e:
    print(f"    Ignoré: {e.response['Error']['Message']}")

# 2. Créer le nouvel agent avec Nova Lite
print(f"[2] Création agent avec modèle {MODEL_ID}...")

# On doit d'abord trouver/créer un rôle pour l'agent
# Utilisons le rôle existant ou créons-en un
iam = boto3.client("iam")
role_name = "choose-paris-bedrock-agent-role"

try:
    role = iam.get_role(RoleName=role_name)
    role_arn = role["Role"]["Arn"]
    print(f"    Rôle existant: {role_arn}")
except ClientError:
    # Créer le rôle
    import json
    trust_policy = {
        "Version": "2012-10-17",
        "Statement": [{
            "Effect": "Allow",
            "Principal": {"Service": "bedrock.amazonaws.com"},
            "Action": "sts:AssumeRole"
        }]
    }
    role = iam.create_role(
        RoleName=role_name,
        AssumeRolePolicyDocument=json.dumps(trust_policy),
        Description="Role for Choose Paris Bedrock Agent",
    )
    role_arn = role["Role"]["Arn"]
    # Ajouter la permission InvokeModel
    iam.put_role_policy(
        RoleName=role_name,
        PolicyName="bedrock-invoke",
        PolicyDocument=json.dumps({
            "Version": "2012-10-17",
            "Statement": [{
                "Effect": "Allow",
                "Action": ["bedrock:InvokeModel", "bedrock:InvokeModelWithResponseStream"],
                "Resource": "*"
            }]
        })
    )
    print(f"    Rôle créé: {role_arn}")
    time.sleep(10)  # Attendre propagation IAM

response = client.create_agent(
    agentName=AGENT_NAME,
    foundationModel=MODEL_ID,
    agentResourceRoleArn=role_arn,
    instruction=INSTRUCTION,
    idleSessionTTLInSeconds=600,
)
new_agent_id = response["agent"]["agentId"]
print(f"    Agent créé: {new_agent_id}")

# 3. Attendre et préparer
print("[3] Attente de l'état NOT_PREPARED...")
for _ in range(12):
    agent = client.get_agent(agentId=new_agent_id)
    status = agent["agent"]["agentStatus"]
    if status != "CREATING":
        break
    time.sleep(5)

print(f"    Status: {status}")
if status == "NOT_PREPARED":
    print("    Préparation...")
    client.prepare_agent(agentId=new_agent_id)
    time.sleep(10)
    agent = client.get_agent(agentId=new_agent_id)
    status = agent["agent"]["agentStatus"]

print()
print("=" * 50)
print("AGENT PRÊT")
print(f"  Agent ID:       {new_agent_id}")
print(f"  Agent Alias ID: TSTALIASID")
print(f"  Model:          {MODEL_ID}")
print(f"  Region:         {REGION}")
print(f"  Status:         {status}")
print("=" * 50)
