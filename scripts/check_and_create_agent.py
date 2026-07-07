#!/usr/bin/env python3
"""
Vérifie les credentials AWS, liste les agents existants,
et crée l'agent si nécessaire.
"""
import sys
import json
import boto3
from botocore.exceptions import NoCredentialsError, ClientError

REGION = "us-west-2"
AGENT_NAME = "choose-paris-budget-advisor"
FOUNDATION_MODEL = "anthropic.claude-3-sonnet-20240229-v1:0"

INSTRUCTION = """Tu es un conseiller expert en arbitrage budgétaire pour Choose Paris Region.

RÈGLES :
1. Toute recommandation DOIT être justifiée par les 4 facteurs : valeur unitaire, momentum, sensibilité événementielle, résilience COVID. Cite les valeurs numériques.
2. Si nb_secret_stat >= 3, signale "Confiance FAIBLE" explicitement.
3. Rappelle TOUJOURS que le score est un proxy corrélationnel, pas une causalité prouvée.
4. Si momentum > 0.7, signale le rendement décroissant.
5. Ne donne JAMAIS une recommandation sans montrer les données.
6. Ne recommande pas d'action sur un marché is_residuel=true.
7. Formate avec tableaux et listes. Chiffres à 2 décimales."""


def main():
    print("=" * 60)
    print("Choose Paris — Agent Bedrock Setup")
    print("=" * 60)

    # 1. Vérifier les credentials
    print("\n[1] Vérification des credentials AWS...")
    try:
        session = boto3.Session(region_name=REGION)
        sts = session.client("sts")
        identity = sts.get_caller_identity()
        account_id = identity["Account"]
        print(f"    Account: {account_id}")
        print(f"    ARN: {identity['Arn']}")
    except NoCredentialsError:
        print("    ERREUR: Aucun credential AWS trouvé.")
        print("    Exécutez: aws configure")
        sys.exit(1)
    except ClientError as e:
        print(f"    ERREUR: {e}")
        sys.exit(1)

    # 2. Lister les agents existants
    print("\n[2] Recherche d'agents Bedrock existants...")
    client = session.client("bedrock-agent", region_name=REGION)

    try:
        agents = client.list_agents()
        summaries = agents.get("agentSummaries", [])
        print(f"    {len(summaries)} agent(s) trouvé(s)")

        agent_id = None
        for a in summaries:
            print(f"    - {a['agentName']} | ID: {a['agentId']} | Status: {a['agentStatus']}")
            if a["agentName"] == AGENT_NAME:
                agent_id = a["agentId"]

        if agent_id:
            print(f"\n    Agent '{AGENT_NAME}' trouvé: {agent_id}")
        else:
            print(f"\n    Agent '{AGENT_NAME}' non trouvé. Création...")
            agent_id = create_agent(client, account_id)

    except ClientError as e:
        print(f"    ERREUR: {e}")
        sys.exit(1)

    # 3. Lister les alias
    print("\n[3] Alias de l'agent...")
    try:
        aliases = client.list_agent_aliases(agentId=agent_id)
        alias_list = aliases.get("agentAliasSummaries", [])
        if alias_list:
            for alias in alias_list:
                print(f"    - {alias['agentAliasName']} | Alias ID: {alias['agentAliasId']}")
        else:
            print("    Aucun alias. Utilisez TSTALIASID (alias draft par défaut).")
    except ClientError as e:
        print(f"    Info alias indisponible: {e}")

    # 4. Résumé
    print("\n" + "=" * 60)
    print("RÉSUMÉ — À copier dans le frontend Streamlit :")
    print("=" * 60)
    print(f"  Agent ID:       {agent_id}")
    print(f"  Agent Alias ID: TSTALIASID")
    print(f"  Region:         {REGION}")
    print("=" * 60)


def create_agent(client, account_id):
    """Crée l'agent Bedrock."""
    role_arn = f"arn:aws:iam::{account_id}:role/choose-paris-bedrock-agent-role"

    response = client.create_agent(
        agentName=AGENT_NAME,
        foundationModel=FOUNDATION_MODEL,
        agentResourceRoleArn=role_arn,
        instruction=INSTRUCTION,
        idleSessionTTLInSeconds=300,
    )
    agent_id = response["agent"]["agentId"]
    print(f"    Agent créé: {agent_id}")

    # Préparer l'agent
    print("    Préparation de l'agent...")
    client.prepare_agent(agentId=agent_id)
    print("    Agent préparé.")

    return agent_id


if __name__ == "__main__":
    main()
