#!/usr/bin/env python3
"""
Diagnostic des permissions Bedrock disponibles pour le rôle hackathon.
Teste chaque opération pour voir ce qui est autorisé.
"""
import boto3
from botocore.exceptions import ClientError

REGION = "us-west-2"
AGENT_ID = "OUUHFNEFLZ"

session = boto3.Session(region_name=REGION)
print(f"Region: {REGION}")
print(f"Identity: {session.client('sts').get_caller_identity()['Arn']}")
print()

# Test 1: bedrock-agent (management)
print("=" * 50)
print("TEST 1: bedrock-agent (management API)")
print("=" * 50)
agent_client = session.client("bedrock-agent")

tests_agent = [
    ("ListAgents", lambda: agent_client.list_agents()),
    ("GetAgent", lambda: agent_client.get_agent(agentId=AGENT_ID)),
]
for name, fn in tests_agent:
    try:
        fn()
        print(f"  {name}: OK")
    except ClientError as e:
        print(f"  {name}: DENIED - {e.response['Error']['Code']}")
    except Exception as e:
        print(f"  {name}: ERROR - {e}")

# Test 2: bedrock-agent-runtime (invocation)
print()
print("=" * 50)
print("TEST 2: bedrock-agent-runtime (invocation API)")
print("=" * 50)
runtime_client = session.client("bedrock-agent-runtime")

try:
    resp = runtime_client.invoke_agent(
        agentId=AGENT_ID,
        agentAliasId="TSTALIASID",
        sessionId="test-diag-001",
        inputText="test",
    )
    # Try to read the stream
    for event in resp.get("completion", []):
        chunk = event.get("chunk", {})
        if "bytes" in chunk:
            print(f"  invoke_agent: OK - got response bytes")
            break
    else:
        print(f"  invoke_agent: OK - stream opened (maybe empty)")
except ClientError as e:
    print(f"  invoke_agent: DENIED - {e.response['Error']['Code']}: {e.response['Error']['Message']}")
except Exception as e:
    print(f"  invoke_agent: ERROR - {e}")

# Test 3: bedrock (model invocation directe)
print()
print("=" * 50)
print("TEST 3: bedrock-runtime (InvokeModel direct)")
print("=" * 50)
bedrock_rt = session.client("bedrock-runtime")

import json
try:
    resp = bedrock_rt.invoke_model(
        modelId="anthropic.claude-3-sonnet-20240229-v1:0",
        contentType="application/json",
        accept="application/json",
        body=json.dumps({
            "anthropic_version": "bedrock-2023-05-31",
            "max_tokens": 50,
            "messages": [{"role": "user", "content": "Dis bonjour"}],
        }),
    )
    body = json.loads(resp["body"].read())
    print(f"  InvokeModel (Claude 3 Sonnet): OK")
    print(f"  Response: {body['content'][0]['text'][:100]}")
except ClientError as e:
    print(f"  InvokeModel (Claude 3 Sonnet): DENIED - {e.response['Error']['Code']}: {e.response['Error']['Message']}")

# Test avec d'autres modèles
for model_id in ["anthropic.claude-3-haiku-20240307-v1:0", "anthropic.claude-instant-v1", "amazon.titan-text-lite-v1"]:
    try:
        if "anthropic" in model_id:
            body = json.dumps({
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 50,
                "messages": [{"role": "user", "content": "Hi"}],
            })
        else:
            body = json.dumps({
                "inputText": "Hi",
                "textGenerationConfig": {"maxTokenCount": 50},
            })
        resp = bedrock_rt.invoke_model(
            modelId=model_id,
            contentType="application/json",
            accept="application/json",
            body=body,
        )
        print(f"  InvokeModel ({model_id}): OK")
    except ClientError as e:
        print(f"  InvokeModel ({model_id}): {e.response['Error']['Code']}")

# Test 4: Converse API
print()
print("=" * 50)
print("TEST 4: bedrock-runtime Converse API")
print("=" * 50)
try:
    resp = bedrock_rt.converse(
        modelId="anthropic.claude-3-sonnet-20240229-v1:0",
        messages=[{"role": "user", "content": [{"text": "Bonjour"}]}],
        inferenceConfig={"maxTokens": 50},
    )
    print(f"  Converse (Claude 3 Sonnet): OK")
    print(f"  Response: {resp['output']['message']['content'][0]['text'][:100]}")
except ClientError as e:
    print(f"  Converse: {e.response['Error']['Code']}: {e.response['Error']['Message']}")

print()
print("=" * 50)
print("DIAGNOSTIC TERMINÉ")
print("=" * 50)
