"""
Choose Paris Budget Agent — Bedrock + Lambda Stack
===================================================
Provisionne :
  - Lambda function (action group)
  - Rôle IAM Bedrock Agent
  - Upload du schema OpenAPI vers S3

Note : Le Bedrock Agent lui-même est créé via la console ou CLI car
aws-cdk-lib ne fournit pas encore de construct L2 stable pour Bedrock Agents.
Le script scripts/create_bedrock_agent.sh automatise la création via CLI.
"""

from aws_cdk import (
    Stack,
    Duration,
    CfnOutput,
    aws_lambda as _lambda,
    aws_iam as iam,
    aws_s3_deployment as s3deploy,
    aws_s3 as s3,
)
from constructs import Construct


class ChooseParisBedrockStack(Stack):

    def __init__(self, scope: Construct, construct_id: str,
                 data_bucket: s3.IBucket, lambda_role: iam.IRole, **kwargs):
        super().__init__(scope, construct_id, **kwargs)

        account_id = Stack.of(self).account
        region = Stack.of(self).region

        # ==================================================================
        # LAMBDA — Action Group
        # ==================================================================
        action_group_fn = _lambda.Function(
            self,
            "ActionGroupFunction",
            function_name="choose-paris-action-group",
            runtime=_lambda.Runtime.PYTHON_3_12,
            handler="handler.lambda_handler",
            code=_lambda.Code.from_asset("../lambda/action_group"),
            role=lambda_role,
            timeout=Duration.seconds(60),
            memory_size=256,
            environment={
                "ATHENA_DATABASE": "choose_paris_db",
                "ATHENA_WORKGROUP": "choose-paris-wg",
            },
        )

        # Permission pour Bedrock d'invoquer la Lambda
        action_group_fn.add_permission(
            "BedrockInvoke",
            principal=iam.ServicePrincipal("bedrock.amazonaws.com"),
            action="lambda:InvokeFunction",
            source_arn=f"arn:aws:bedrock:{region}:{account_id}:agent/*",
        )

        # ==================================================================
        # Upload OpenAPI schema vers S3
        # ==================================================================
        s3deploy.BucketDeployment(
            self,
            "SchemaDeployment",
            sources=[s3deploy.Source.asset("../lambda/action_group",
                                          exclude=["*.py", "*.pyc", "__pycache__"])],
            destination_bucket=data_bucket,
            destination_key_prefix="bedrock/",
        )

        # ==================================================================
        # Rôle Bedrock Agent
        # ==================================================================
        bedrock_role = iam.Role(
            self,
            "BedrockAgentRole",
            role_name="choose-paris-bedrock-agent-role",
            assumed_by=iam.ServicePrincipal("bedrock.amazonaws.com"),
        )

        bedrock_role.add_to_policy(
            iam.PolicyStatement(
                sid="InvokeLambda",
                actions=["lambda:InvokeFunction"],
                resources=[action_group_fn.function_arn],
            )
        )
        bedrock_role.add_to_policy(
            iam.PolicyStatement(
                sid="BedrockModel",
                actions=["bedrock:InvokeModel"],
                resources=[
                    f"arn:aws:bedrock:{region}::foundation-model/anthropic.claude-3-sonnet*",
                    f"arn:aws:bedrock:{region}::foundation-model/anthropic.claude-3-5-sonnet*",
                ],
            )
        )
        bedrock_role.add_to_policy(
            iam.PolicyStatement(
                sid="S3ReadSchema",
                actions=["s3:GetObject"],
                resources=[f"{data_bucket.bucket_arn}/bedrock/*"],
            )
        )

        # ==================================================================
        # OUTPUTS
        # ==================================================================
        CfnOutput(self, "LambdaFunctionArn", value=action_group_fn.function_arn)
        CfnOutput(self, "LambdaFunctionName", value=action_group_fn.function_name)
        CfnOutput(self, "BedrockAgentRoleArn", value=bedrock_role.role_arn)
        CfnOutput(self, "SchemaS3Path",
                  value=f"s3://{data_bucket.bucket_name}/bedrock/openapi_schema.json")
