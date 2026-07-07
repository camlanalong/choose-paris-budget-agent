#!/usr/bin/env python3
# ============================================================================
# Choose Paris Budget Agent — CDK Entry Point
# ============================================================================
# Commandes de déploiement :
#   cd cdk/
#   python3 -m venv .venv && source .venv/bin/activate
#   pip install -r requirements.txt
#   cdk bootstrap aws://<ACCOUNT_ID>/eu-west-1   (une seule fois par compte/région)
#   cdk deploy --all
# ============================================================================

import aws_cdk as cdk

from stacks.infrastructure_stack import ChooseParisInfrastructureStack
from stacks.bedrock_stack import ChooseParisBedrockStack

app = cdk.App()

env = cdk.Environment(
    # Remplacer par votre account/region ou utiliser :
    # account=os.environ["CDK_DEFAULT_ACCOUNT"],
    # region=os.environ["CDK_DEFAULT_REGION"],
    region="eu-west-1",
)

# Stack 1 : Infra (S3, Glue, Athena, IAM)
infra_stack = ChooseParisInfrastructureStack(
    app,
    "ChooseParisInfraStack",
    env=env,
    description="Choose Paris Region — Infra (S3, Glue, Athena)",
)

# Stack 2 : Bedrock Agent (Lambda action group + rôle Bedrock)
bedrock_stack = ChooseParisBedrockStack(
    app,
    "ChooseParisBedrockStack",
    data_bucket=infra_stack.bucket,
    lambda_role=infra_stack.lambda_role,
    env=env,
    description="Choose Paris Region — Lambda Action Group + Bedrock Agent",
)
bedrock_stack.add_dependency(infra_stack)

app.synth()
