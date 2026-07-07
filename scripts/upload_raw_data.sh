#!/usr/bin/env bash
# ============================================================================
# Upload des données sources vers S3 raw/
# Usage : ./scripts/upload_raw_data.sh
# ============================================================================
set -euo pipefail

# Récupérer l'account ID automatiquement
ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
BUCKET="choose-paris-budget-agent-${ACCOUNT_ID}"

# Chemin local des données sources
DATA_DIR="/Users/camlana/Downloads/Hackathon 2026"

echo "=== Upload des données vers s3://${BUCKET}/raw/ ==="

# 1. ATR (CSV ~ 50 Mo)
echo "[1/2] Upload ATR_2014_2025_long.csv..."
aws s3 cp "${DATA_DIR}/ATR_2014_2025_long.csv" "s3://${BUCKET}/raw/ATR_2014_2025_long.csv"

# 2. Événements publics (XLSX ~ 150 Mo)
echo "[2/2] Upload evenements-publics-cibul.xlsx..."
aws s3 cp "${DATA_DIR}/evenements-publics-cibul.xlsx" "s3://${BUCKET}/raw/evenements-publics-cibul.xlsx"

echo ""
echo "=== Upload terminé ==="
echo "Vérification :"
aws s3 ls "s3://${BUCKET}/raw/" --human-readable
