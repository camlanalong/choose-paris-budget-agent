#!/usr/bin/env python3
"""Trouve les modèles Bedrock disponibles sur ce compte."""
import json
import boto3
from botocore.exceptions import ClientError

REGION = "us-west-2"
client = boto3.client("bedrock", region_name=REGION)

# Lister les modèles fondation disponibles
print("Modèles disponibles (Anthropic + Amazon) :")
print("=" * 60)

try:
    resp = client.list_foundation_models()
    for model in resp.get("modelSummaries", []):
        provider = model.get("providerName", "")
        model_id = model.get("modelId", "")
        name = model.get("modelName", "")
        status = model.get("modelLifecycle", {}).get("status", "?")
        if provider in ("Anthropic", "Amazon") and "embed" not in model_id.lower():
            print(f"  {model_id:55s} | {status:10s} | {name}")
except ClientError as e:
    print(f"  ListFoundationModels: {e.response['Error']['Code']}")
    print("  Essayons InvokeModel directement sur des modèles récents...")

# Test direct de modèles récents
print()
print("=" * 60)
print("Test direct InvokeModel sur modèles récents :")
print("=" * 60)

rt = boto3.client("bedrock-runtime", region_name=REGION)
models_to_test = [
    "anthropic.claude-3-5-sonnet-20241022-v2:0",
    "anthropic.claude-3-5-sonnet-20240620-v1:0",
    "anthropic.claude-3-5-haiku-20241022-v1:0",
    "anthropic.claude-3-haiku-20240307-v1:0",
    "us.anthropic.claude-3-5-sonnet-20241022-v2:0",
    "us.anthropic.claude-3-5-haiku-20241022-v1:0",
    "us.anthropic.claude-3-7-sonnet-20250219-v1:0",
    "amazon.nova-lite-v1:0",
    "amazon.nova-micro-v1:0",
    "amazon.nova-pro-v1:0",
]

for mid in models_to_test:
    try:
        body = json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 10,
            "messages": [{"role": "user", "content": "Hi"}],
        }) if "anthropic" in mid else json.dumps({
            "inferenceConfig": {"max_new_tokens": 10},
            "messages": [{"role": "user", "content": [{"text": "Hi"}]}],
        })

        resp = rt.invoke_model(modelId=mid, contentType="application/json",
                               accept="application/json", body=body)
        print(f"  {mid:55s} -> OK")
    except ClientError as e:
        code = e.response["Error"]["Code"]
        msg = e.response["Error"]["Message"][:80]
        print(f"  {mid:55s} -> {code}: {msg}")
    except Exception as e:
        print(f"  {mid:55s} -> ERROR: {e}")

# Test Converse API (plus simple, pas besoin de body format spécifique)
print()
print("=" * 60)
print("Test Converse API :")
print("=" * 60)
for mid in models_to_test:
    try:
        resp = rt.converse(
            modelId=mid,
            messages=[{"role": "user", "content": [{"text": "Hi"}]}],
            inferenceConfig={"maxTokens": 10},
        )
        text = resp["output"]["message"]["content"][0]["text"]
        print(f"  {mid:55s} -> OK: '{text}'")
    except ClientError as e:
        code = e.response["Error"]["Code"]
        print(f"  {mid:55s} -> {code}")
    except Exception as e:
        print(f"  {mid:55s} -> {e}")
