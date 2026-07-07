#!/usr/bin/env python3
"""Liste les agents Bedrock et leurs alias."""
import boto3

client = boto3.client("bedrock-agent", region_name="eu-west-1")
agents = client.list_agents()

for a in agents.get("agentSummaries", []):
    agent_id = a["agentId"]
    print(f"Agent: {a['agentName']}  |  ID: {agent_id}  |  Status: {a['agentStatus']}")

    # Lister les alias
    try:
        aliases = client.list_agent_aliases(agentId=agent_id)
        for alias in aliases.get("agentAliasSummaries", []):
            print(f"  Alias: {alias['agentAliasName']}  |  Alias ID: {alias['agentAliasId']}")
    except Exception as e:
        print(f"  (pas d'alias ou erreur: {e})")

if not agents.get("agentSummaries"):
    print("Aucun agent Bedrock trouvé dans eu-west-1.")
    print("Avez-vous exécuté scripts/create_bedrock_agent.sh ?")
