"""
Choose Paris Budget Agent — Infrastructure Stack (CDK Python)

Provisionne :
  1. Bucket S3 (raw/ + cleaned/ + metadata/ + athena-results/)
  2. Rôle IAM Glue (lecture raw, écriture cleaned/metadata/covid_cache)
  3. Glue Job Python Shell (référence script externe)
  4. Base de données Athena + Workgroup
  5. Rôle IAM Lambda (accès Athena + lecture S3 cleaned)

Nommage aligné sur design.md.
"""

from aws_cdk import (
    Stack,
    RemovalPolicy,
    Duration,
    CfnOutput,
    aws_s3 as s3,
    aws_iam as iam,
    aws_glue as glue,
    aws_athena as athena,
)
from constructs import Construct


class ChooseParisInfrastructureStack(Stack):
    """Stack unique pour le hackathon — toutes les ressources infra."""

    def __init__(self, scope: Construct, construct_id: str, **kwargs) -> None:
        super().__init__(scope, construct_id, **kwargs)

        account_id = Stack.of(self).account
        region = Stack.of(self).region

        # ====================================================================
        # 1. BUCKET S3
        # ====================================================================
        bucket = s3.Bucket(
            self,
            "DataBucket",
            bucket_name=f"choose-paris-budget-agent-{account_id}",
            versioned=True,
            removal_policy=RemovalPolicy.DESTROY,  # Hackathon — nettoyage facile
            auto_delete_objects=True,
            block_public_access=s3.BlockPublicAccess.BLOCK_ALL,
            encryption=s3.BucketEncryption.S3_MANAGED,
        )

        # ====================================================================
        # 2. RÔLE IAM GLUE
        # ====================================================================
        glue_role = iam.Role(
            self,
            "GlueJobRole",
            role_name="choose-paris-glue-role",
            assumed_by=iam.ServicePrincipal("glue.amazonaws.com"),
            managed_policies=[
                # Politique minimale pour les logs CloudWatch du job Glue
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AWSGlueServiceRole"
                ),
            ],
        )

        # Lecture sur raw/
        glue_role.add_to_policy(
            iam.PolicyStatement(
                sid="S3ReadRaw",
                actions=["s3:GetObject", "s3:ListBucket"],
                resources=[
                    bucket.bucket_arn,
                    f"{bucket.bucket_arn}/raw/*",
                ],
            )
        )

        # Écriture sur cleaned/, metadata/, covid_cache/
        glue_role.add_to_policy(
            iam.PolicyStatement(
                sid="S3WriteCleaned",
                actions=["s3:PutObject", "s3:DeleteObject"],
                resources=[
                    f"{bucket.bucket_arn}/cleaned/*",
                    f"{bucket.bucket_arn}/metadata/*",
                    f"{bucket.bucket_arn}/covid_cache/*",
                ],
            )
        )

        # Athena DDL (pour CREATE TABLE en fin de job)
        glue_role.add_to_policy(
            iam.PolicyStatement(
                sid="AthenaDDL",
                actions=[
                    "athena:StartQueryExecution",
                    "athena:GetQueryExecution",
                    "athena:GetQueryResults",
                ],
                resources=["*"],
            )
        )

        # Écriture résultats Athena (nécessaire pour StartQueryExecution)
        glue_role.add_to_policy(
            iam.PolicyStatement(
                sid="S3WriteAthenaResults",
                actions=["s3:PutObject", "s3:GetObject"],
                resources=[f"{bucket.bucket_arn}/athena-results/*"],
            )
        )

        # Glue Catalog (pour créer/mettre à jour la table)
        glue_role.add_to_policy(
            iam.PolicyStatement(
                sid="GlueCatalog",
                actions=[
                    "glue:GetDatabase",
                    "glue:CreateDatabase",
                    "glue:CreateTable",
                    "glue:UpdateTable",
                    "glue:GetTable",
                    "glue:BatchCreatePartition",
                ],
                resources=["*"],
            )
        )

        # ====================================================================
        # 3. GLUE JOB (Python Shell)
        # ====================================================================
        #
        # Le script feature_engineering.py doit être uploadé dans :
        #   s3://choose-paris-budget-agent-<account>/glue-scripts/feature_engineering.py
        #
        # Commande d'upload :
        #   aws s3 cp ../glue/feature_engineering.py \
        #       s3://choose-paris-budget-agent-<account>/glue-scripts/
        #
        glue_job = glue.CfnJob(
            self,
            "FeatureEngineeringJob",
            name="choose-paris-glue-feature-engineering",
            role=glue_role.role_arn,
            command=glue.CfnJob.JobCommandProperty(
                name="pythonshell",
                python_version="3.9",
                script_location=(
                    f"s3://{bucket.bucket_name}/glue-scripts/feature_engineering.py"
                ),
            ),
            glue_version="3.0",
            max_capacity=1.0,  # 1 DPU = 16 Go RAM — suffisant pour < 200 Mo
            max_retries=0,
            timeout=30,  # minutes
            default_arguments={
                "--S3_BUCKET": bucket.bucket_name,
                "--RAW_PREFIX": "raw/",
                "--CLEANED_PREFIX": "cleaned/",
                "--ATHENA_DATABASE": "choose_paris_db",
                "--ATHENA_WORKGROUP": "choose-paris-wg",
                "--additional-python-modules": "openpyxl==3.1.2,pandas==2.0.3,pyarrow==14.0.2",
                "--job-language": "python",
            },
        )

        # ====================================================================
        # 4. ATHENA — Base de données + Workgroup
        # ====================================================================
        athena_db = glue.CfnDatabase(
            self,
            "AthenaDatabase",
            catalog_id=account_id,
            database_input=glue.CfnDatabase.DatabaseInputProperty(
                name="choose_paris_db",
                description="Base de données pour l'agent d'arbitrage budgétaire Choose Paris Region",
            ),
        )

        athena_workgroup = athena.CfnWorkGroup(
            self,
            "AthenaWorkgroup",
            name="choose-paris-wg",
            state="ENABLED",
            work_group_configuration=athena.CfnWorkGroup.WorkGroupConfigurationProperty(
                result_configuration=athena.CfnWorkGroup.ResultConfigurationProperty(
                    output_location=f"s3://{bucket.bucket_name}/athena-results/",
                ),
                enforce_work_group_configuration=True,
                publish_cloud_watch_metrics_enabled=True,
                bytes_scanned_cutoff_per_query=100_000_000,  # 100 Mo — garde-fou coût
            ),
            recursive_delete_option=True,
        )

        # ====================================================================
        # 5. RÔLE IAM LAMBDA (Action Group Bedrock)
        # ====================================================================
        lambda_role = iam.Role(
            self,
            "LambdaActionGroupRole",
            role_name="choose-paris-lambda-role",
            assumed_by=iam.ServicePrincipal("lambda.amazonaws.com"),
            managed_policies=[
                iam.ManagedPolicy.from_aws_managed_policy_name(
                    "service-role/AWSLambdaBasicExecutionRole"
                ),
            ],
        )

        # Athena query
        lambda_role.add_to_policy(
            iam.PolicyStatement(
                sid="AthenaQuery",
                actions=[
                    "athena:StartQueryExecution",
                    "athena:GetQueryExecution",
                    "athena:GetQueryResults",
                    "athena:GetWorkGroup",
                ],
                resources=[
                    f"arn:aws:athena:{region}:{account_id}:workgroup/choose-paris-wg",
                ],
            )
        )

        # Lecture S3 cleaned + résultats Athena
        lambda_role.add_to_policy(
            iam.PolicyStatement(
                sid="S3ReadCleaned",
                actions=["s3:GetObject", "s3:ListBucket", "s3:GetBucketLocation"],
                resources=[
                    bucket.bucket_arn,
                    f"{bucket.bucket_arn}/cleaned/*",
                    f"{bucket.bucket_arn}/athena-results/*",
                ],
            )
        )

        # Écriture résultats Athena (Athena écrit les résultats dans S3)
        lambda_role.add_to_policy(
            iam.PolicyStatement(
                sid="S3WriteAthenaResults",
                actions=["s3:PutObject"],
                resources=[f"{bucket.bucket_arn}/athena-results/*"],
            )
        )

        # Glue Catalog en lecture (Athena en a besoin pour résoudre la table)
        lambda_role.add_to_policy(
            iam.PolicyStatement(
                sid="GlueReadCatalog",
                actions=["glue:GetTable", "glue:GetDatabase", "glue:GetPartitions"],
                resources=["*"],
            )
        )

        # ====================================================================
        # EXPORTS (pour inter-stack)
        # ====================================================================
        self.bucket = bucket
        self.lambda_role = lambda_role

        # ====================================================================
        # OUTPUTS
        # ====================================================================
        CfnOutput(self, "BucketName", value=bucket.bucket_name,
                  description="Nom du bucket S3")
        CfnOutput(self, "GlueJobName", value=glue_job.name,
                  description="Nom du Glue Job")
        CfnOutput(self, "GlueRoleArn", value=glue_role.role_arn,
                  description="ARN du rôle Glue")
        CfnOutput(self, "LambdaRoleArn", value=lambda_role.role_arn,
                  description="ARN du rôle Lambda")
        CfnOutput(self, "AthenaDatabaseName", value="choose_paris_db",
                  description="Nom de la base Athena")
        CfnOutput(self, "AthenaWorkgroupName", value=athena_workgroup.name,
                  description="Nom du workgroup Athena")
