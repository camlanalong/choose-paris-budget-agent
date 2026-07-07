#!/usr/bin/env python3
"""Test des modèles ACTIVE sur ce compte."""
import json
import boto3
from botocore.exceptions import ClientError

REGION = "us-west-2"
rt = boto3.client("bedrock-runtime", region_name=REGION)

models = [
    "anthropic.claude-sonnet-4-20250514-v1:0",
    "anthropic.claude-haiku-4-5-20251001-v1:0",
    "anthropic.claude-sonnet-4-5-20250929-v1:0",
    "anthropic.claude-sonnet-5",
    "anthropic.claude-sonnet-4-6",
    "amazon.nova-lite-v1:0",
    "amazon.nova-2-lite-v1:0",
    "amazon.nova-2-sonic-v1:0",
]

print("Test Converse API sur modèles ACTIVE :")
print("=" * 60)
working_models = []

for mid in models:
    try:
        resp = rt.converse(
            modelId=mid,
            messages=[{"role": "user", "content": [{"text": "Dis bonjour en une phrase"}]}],
            inferenceConfig={"maxTokens": 30},
        )
        text = resp["output"]["message"]["content"][0]["text"]
        print(f"  {mid:50s} -> OK: '{text[:60]}'")
        working_models.append(mid)
    except ClientError as e:
        code = e.response["Error"]["Code"]
        msg = e.response["Error"]["Message"][:60]
        print(f"  {mid:50s} -> {code}: {msg}")

print()
print("=" * 60)
print(f"MODÈLES FONCTIONNELS : {len(working_models)}")
for m in working_models:
    print(f"  - {m}")

if working_models:
    print(f"\nRECOMMANDATION: Utiliser '{working_models[0]}' pour l'agent Bedrock")
