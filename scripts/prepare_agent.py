#!/usr/bin/env python3
"""Prépare l'agent Bedrock après création."""
import time
import boto3

AGENT_ID = "OUUHFNEFLZ"
REGION = "us-west-2"

client = boto3.client("bedrock-agent", region_name=REGION)

# Attendre que l'agent sorte de l'état Creating
for i in range(12):
    agent = client.get_agent(agentId=AGENT_ID)
    status = agent["agent"]["agentStatus"]
    print(f"  Status: {status}")
    if status != "CREATING":
        break
    time.sleep(5)

if status in ("NOT_PREPARED", "FAILED"):
    print("Préparation de l'agent...")
    client.prepare_agent(agentId=AGENT_ID)
    print("Commande prepare envoyée. Attente...")
    time.sleep(10)
    agent = client.get_agent(agentId=AGENT_ID)
    status = agent["agent"]["agentStatus"]
    print(f"  Nouveau status: {status}")

print("\n" + "=" * 50)
print("RÉSULTAT :")
print(f"  Agent ID:       {AGENT_ID}")
print(f"  Agent Alias ID: TSTALIASID")
print(f"  Region:         {REGION}")
print(f"  Status:         {status}")
print("=" * 50)
