#!/usr/bin/env python3
"""
Choose Paris Budget Agent — Glue Python Shell Job
==================================================
Script de feature engineering : ingestion ATR + événements + résilience COVID.

Compatible AWS Glue Python Shell 3.0 (Python 3.9, 1 DPU).
Dépendances (via --additional-python-modules) : openpyxl==3.1.2,pandas==2.0.3,pyarrow==14.0.2,requests==2.31.0

Usage local (test) :
    python feature_engineering.py --S3_BUCKET=choose-paris-budget-agent-xxx \
        --RAW_PREFIX=raw/ --CLEANED_PREFIX=cleaned/ \
        --ATHENA_DATABASE=choose_paris_db --ATHENA_WORKGROUP=choose-paris-wg
"""

import sys
import os
import io
import json
import time
import logging
import tempfile
from datetime import datetime
from typing import Optional

import numpy as np
import boto3
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import requests

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s — %(message)s",
    datefmt="%Y-%m-%dT%H:%M:%S",
)
logger = logging.getLogger("choose-paris-glue")

# ---------------------------------------------------------------------------
# Constantes
# ---------------------------------------------------------------------------
MCP_ENDPOINT = "https://mcp.data.gouv.fr/mcp"
REST_ENDPOINT = "https://www.data.gouv.fr/api/1/datasets/"
MCP_TIMEOUT_S = 5
REST_TIMEOUT_S = 10

EVENT_KEYWORDS = frozenset([
    "concert", "festival", "match", "tournoi", "salon",
    "exposition", "spectacle", "gala", "finale", "championnat",
])
EVENT_VENUES = frozenset([
    "stade de france", "accor arena", "roland garros",
    "zénith", "bercy", "parc des princes",
])
IDF_REGIONS = frozenset(["île-de-france", "ile-de-france", "idf"])

WEIGHTS = {
    "valeur_unitaire": 0.35,
    "momentum": 0.25,
    "sensibilite_event": 0.20,
    "resilience_covid": 0.20,
}


# ===========================================================================
# UTILITAIRES
# ===========================================================================

def get_job_args() -> dict:
    """Parse les arguments du job Glue (--KEY=VALUE)."""
    args = {}
    for arg in sys.argv[1:]:
        if arg.startswith("--"):
            parts = arg[2:].split("=", 1)
            if len(parts) == 2:
                args[parts[0]] = parts[1]
    return args


def s3_read_bytes(s3, bucket: str, key: str) -> bytes:
    """Lit un objet S3 intégralement en mémoire."""
    logger.info(f"  S3 GET s3://{bucket}/{key}")
    try:
        resp = s3.get_object(Bucket=bucket, Key=key)
        data = resp["Body"].read()
        logger.info(f"    -> {len(data)/1_048_576:.1f} Mo")
        return data
    except s3.exceptions.NoSuchKey:
        raise FileNotFoundError(f"Fichier introuvable : s3://{bucket}/{key}")


def normalize_minmax(s: pd.Series) -> pd.Series:
    """Min-max [0,1]. Retourne 0.5 si série constante."""
    lo, hi = s.min(), s.max()
    if hi == lo:
        return pd.Series(0.5, index=s.index)
    return (s - lo) / (hi - lo)


def athena_execute(client, sql: str, database: str, workgroup: str):
    """Exécute une requête Athena avec polling (max 60 s)."""
    logger.info(f"  Athena: {sql[:100]}...")
    resp = client.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Database": database},
        WorkGroup=workgroup,
    )
    qid = resp["QueryExecutionId"]
    for _ in range(60):
        st = client.get_query_execution(QueryExecutionId=qid)
        state = st["QueryExecution"]["Status"]["State"]
        if state == "SUCCEEDED":
            logger.info(f"    Athena SUCCEEDED ({qid})")
            return
        if state in ("FAILED", "CANCELLED"):
            reason = st["QueryExecution"]["Status"].get("StateChangeReason", "?")
            raise RuntimeError(f"Athena {state}: {reason}")
        time.sleep(1)
    raise TimeoutError(f"Athena timeout 60 s ({qid})")


# ===========================================================================
# ÉTAPE 1 — Ingestion ATR
# ===========================================================================

def step1_ingest_atr(s3, bucket: str, raw_prefix: str) -> pd.DataFrame:
    """
    Lit ATR_2014_2025_long.csv depuis S3 raw/.
    Filtre geo_level='Marche_Emetteur', applique value_flag, pivote les
    indicateurs et calcule valeur unitaire + momentum par (year, geo_name).
    """
    logger.info("=" * 60)
    logger.info("ÉTAPE 1 — Ingestion ATR")
    logger.info("=" * 60)

    raw = s3_read_bytes(s3, bucket, f"{raw_prefix}ATR_2014_2025_long.csv")
    df = pd.read_csv(io.BytesIO(raw), low_memory=False)
    logger.info(f"  Lignes brutes : {len(df):,}")

    # Filtre marché émetteur
    df = df[df["geo_level"] == "Marche_Emetteur"].copy()
    # Exclusion Total (sécurité)
    df = df[~df["geo_name"].str.contains(r"(?i)^total", na=False)]

    # value_flag
    df["is_residuel"] = (df["value_flag"] == "calcule_residuel")
    exclude_mask = df["value_flag"].isin(["secret_statistique", "non_applicable"])
    df.loc[exclude_mask, "value"] = np.nan
    df["value"] = pd.to_numeric(df["value"], errors="coerce")

    # Comptage secret_stat par (year, geo_name)
    secret_counts = (
        df[df["value_flag"] == "secret_statistique"]
        .groupby(["year", "geo_name"]).size()
        .reset_index(name="nb_secret_stat")
    )

    # Agrégation : moyenne de 'value' par (year, geo_name)
    agg = (
        df.groupby(["year", "geo_name", "is_residuel"])
        .agg(valeur_unitaire_raw=("value", "mean"), nb_obs_valides=("value", "count"))
        .reset_index()
    )

    # Momentum : log(1 + max(0, growth_yoy))
    agg = agg.sort_values(["geo_name", "year"])
    agg["val_lag"] = agg.groupby("geo_name")["valeur_unitaire_raw"].shift(1)
    agg["growth"] = (agg["valeur_unitaire_raw"] - agg["val_lag"]) / agg["val_lag"].abs().clip(lower=1e-6)
    agg["momentum_raw"] = np.log1p(agg["growth"].clip(lower=0))

    # Merge secret counts
    agg = agg.merge(secret_counts, on=["year", "geo_name"], how="left")
    agg["nb_secret_stat"] = agg["nb_secret_stat"].fillna(0).astype(int)

    result = agg[["year", "geo_name", "is_residuel", "valeur_unitaire_raw",
                  "momentum_raw", "nb_obs_valides", "nb_secret_stat"]].copy()

    n_markets = result["geo_name"].nunique()
    logger.info(f"  Marchés uniques : {n_markets} (attendu ~69)")
    logger.info(f"  Lignes résultat : {len(result):,}")
    return result


# ===========================================================================
# ÉTAPE 2 — Événements (streaming XLSX)
# ===========================================================================

def step2_ingest_events(s3, bucket: str, raw_prefix: str) -> pd.DataFrame:
    """
    Lit evenements-publics-cibul.xlsx en streaming (openpyxl read_only).
    Filtre IDF + mots-clés/lieux. Retourne nb_events_idf par année.
    """
    from openpyxl import load_workbook

    logger.info("=" * 60)
    logger.info("ÉTAPE 2 — Événements (streaming)")
    logger.info("=" * 60)

    key = f"{raw_prefix}evenements-publics-cibul.xlsx"
    tmp = os.path.join(tempfile.gettempdir(), "events.xlsx")
    logger.info(f"  Téléchargement s3://{bucket}/{key} -> {tmp}")
    s3.download_file(bucket, key, tmp)
    logger.info(f"  Taille : {os.path.getsize(tmp)/1_048_576:.1f} Mo")

    wb = load_workbook(tmp, read_only=True, data_only=True)
    ws = wb.active

    # Détecter les colonnes depuis le header
    col_idx = {}
    events_per_year: dict[int, int] = {}
    total_rows = 0
    matched = 0

    for i, row in enumerate(ws.iter_rows(values_only=True)):
        if i == 0:
            header = [str(c).strip().lower() if c else "" for c in row]
            for pos, name in enumerate(header):
                if "région" in name or "region" in name:
                    col_idx["region"] = pos
                elif "mots" in name and "clé" in name:
                    col_idx["kw"] = pos
                elif "nom du lieu" in name or name == "lieu":
                    col_idx["lieu"] = pos
                elif "date" in name and "début" in name:
                    col_idx["date"] = pos
                elif "date" in name and col_idx.get("date") is None:
                    col_idx["date"] = pos
            logger.info(f"  Colonnes détectées : {col_idx}")
            continue

        total_rows += 1
        region = str(row[col_idx.get("region", 0)] or "").lower()
        if not any(r in region for r in IDF_REGIONS):
            continue

        kw = str(row[col_idx.get("kw", 0)] or "").lower()
        lieu = str(row[col_idx.get("lieu", 0)] or "").lower()
        combined = f"{kw} {lieu}"

        if not (any(k in combined for k in EVENT_KEYWORDS) or any(v in lieu for v in EVENT_VENUES)):
            continue

        matched += 1
        date_val = row[col_idx.get("date", 0)] if "date" in col_idx else None
        year = None
        if isinstance(date_val, datetime):
            year = date_val.year
        elif isinstance(date_val, str):
            for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y"):
                try:
                    year = datetime.strptime(date_val[:10], fmt).year
                    break
                except (ValueError, IndexError):
                    pass
        if year and 2014 <= year <= 2025:
            events_per_year[year] = events_per_year.get(year, 0) + 1

    wb.close()
    try:
        os.remove(tmp)
    except OSError:
        pass

    logger.info(f"  Lignes parcourues : {total_rows:,}")
    logger.info(f"  Matchées IDF+kw : {matched:,}")
    logger.info(f"  Par année : {dict(sorted(events_per_year.items()))}")

    if not events_per_year:
        logger.warning("  Aucun événement IDF trouvé — densité=0")
        events_per_year = {y: 0 for y in range(2014, 2026)}

    return pd.DataFrame(sorted(events_per_year.items()), columns=["year", "nb_events_idf"])


# ===========================================================================
# ÉTAPE 3 — Résilience COVID (MCP + fallback REST)
# ===========================================================================

def step3_covid_resilience(markets: list[str]) -> pd.DataFrame:
    """
    Pour chaque marché, tente MCP data.gouv.fr puis fallback API REST.
    Log la source utilisée pour chaque pays.
    """
    logger.info("=" * 60)
    logger.info("ÉTAPE 3 — Résilience COVID (MCP + REST fallback)")
    logger.info("=" * 60)

    rows = []
    sources = {}

    for market in markets:
        score, src = _covid_for_market(market)
        rows.append({"geo_name": market, "resilience_covid_raw": score})
        sources[market] = src

    mcp_n = sum(1 for v in sources.values() if v == "MCP")
    rest_n = sum(1 for v in sources.values() if v == "REST")
    default_n = sum(1 for v in sources.values() if v == "DEFAULT")
    logger.info(f"  Sources — MCP:{mcp_n}  REST:{rest_n}  Default:{default_n}")
    logger.info(f"  Détail : {json.dumps(sources, ensure_ascii=False)}")

    return pd.DataFrame(rows)


def _covid_for_market(market: str) -> tuple[float, str]:
    """Tente MCP, puis REST, puis valeur par défaut."""
    # --- MCP ---
    try:
        payload = {
            "jsonrpc": "2.0",
            "method": "tools/call",
            "params": {
                "name": "search_datasets",
                "arguments": {"query": f"COVID-19 tourism {market}", "page_size": 5},
            },
            "id": 1,
        }
        r = requests.post(MCP_ENDPOINT, json=payload, timeout=MCP_TIMEOUT_S)
        if r.status_code == 200:
            data = r.json()
            content = data.get("result", {}).get("content", [])
            if content:
                score = min(0.9, 0.4 + 0.1 * len(content))
                return score, "MCP"
    except Exception as e:
        logger.debug(f"  MCP fail [{market}]: {e}")

    # --- REST fallback ---
    try:
        r = requests.get(
            REST_ENDPOINT,
            params={"q": f"COVID-19 {market}", "page_size": 5},
            timeout=REST_TIMEOUT_S,
        )
        if r.status_code == 200:
            datasets = r.json().get("data", [])
            for ds in datasets:
                if "covid" in ds.get("title", "").lower():
                    lu = ds.get("last_update")
                    if lu:
                        try:
                            dt = datetime.fromisoformat(lu.replace("Z", "+00:00"))
                            days = (datetime.now(dt.tzinfo) - dt).days
                            return max(0.3, min(0.9, 1.0 - days / 1000)), "REST"
                        except (ValueError, TypeError):
                            pass
                    return 0.55, "REST"
    except Exception as e:
        logger.debug(f"  REST fail [{market}]: {e}")

    # --- Default (dégradation gracieuse) ---
    logger.warning(f"  Aucune donnée COVID pour {market} — score=0.5")
    return 0.5, "DEFAULT"


# ===========================================================================
# ÉTAPE 4 — Jointure, score composite, écriture Parquet
# ===========================================================================

def step4_join_score_write(
    df_atr: pd.DataFrame,
    df_events: pd.DataFrame,
    df_covid: pd.DataFrame,
    s3, bucket: str, cleaned_prefix: str,
) -> pd.DataFrame:
    """Joint les 3 sources, normalise, calcule le score, écrit Parquet."""
    logger.info("=" * 60)
    logger.info("ÉTAPE 4 — Jointure + Score + Parquet")
    logger.info("=" * 60)

    # Jointures
    df = df_atr.merge(df_events, on="year", how="left")
    df = df.merge(df_covid, on="geo_name", how="left")
    df["nb_events_idf"] = df["nb_events_idf"].fillna(0)
    df["resilience_covid_raw"] = df["resilience_covid_raw"].fillna(0.5)

    # Sensibilité événementielle (produit des variations)
    df = df.sort_values(["geo_name", "year"])
    df["ev_delta"] = df.groupby("geo_name")["nb_events_idf"].pct_change().fillna(0)
    df["val_delta"] = df.groupby("geo_name")["valeur_unitaire_raw"].pct_change().fillna(0)
    df["sensibilite_raw"] = (df["ev_delta"] * df["val_delta"]).clip(-1, 1)

    # Normalisation [0,1]
    df["valeur_unitaire"] = normalize_minmax(df["valeur_unitaire_raw"])
    df["momentum"] = normalize_minmax(df["momentum_raw"])
    df["sensibilite_event"] = normalize_minmax(df["sensibilite_raw"])
    df["resilience_covid"] = normalize_minmax(df["resilience_covid_raw"])

    # Score composite
    df["score_composite"] = (
        WEIGHTS["valeur_unitaire"] * df["valeur_unitaire"]
        + WEIGHTS["momentum"] * df["momentum"]
        + WEIGHTS["sensibilite_event"] * df["sensibilite_event"]
        + WEIGHTS["resilience_covid"] * df["resilience_covid"]
    )

    # Métadonnées
    now = datetime.utcnow()
    df["run_timestamp"] = now.isoformat() + "Z"
    df["dataset_version"] = now.strftime("%Y%m%d")

    # Colonnes de sortie
    out_cols = [
        "year", "geo_name", "is_residuel",
        "valeur_unitaire", "momentum", "sensibilite_event", "resilience_covid",
        "score_composite", "nb_obs_valides", "nb_secret_stat",
        "nb_events_idf", "run_timestamp", "dataset_version",
    ]
    df_out = df[out_cols].copy()

    # Écriture Parquet partitionné par year
    logger.info(f"  Écriture s3://{bucket}/{cleaned_prefix}market_scores/")
    for yr in sorted(df_out["year"].dropna().unique()):
        yr_int = int(yr)
        part = df_out[df_out["year"] == yr_int].drop(columns=["year"])
        buf = io.BytesIO()
        table = pa.Table.from_pandas(part, preserve_index=False)
        pq.write_table(table, buf, compression="snappy")
        s3_key = f"{cleaned_prefix}market_scores/year={yr_int}/data.parquet"
        s3.put_object(Bucket=bucket, Key=s3_key, Body=buf.getvalue())
        logger.info(f"    {s3_key} ({len(part)} lignes)")

    # Manifeste
    manifest = {
        "run_timestamp": now.isoformat() + "Z",
        "dataset_version": now.strftime("%Y%m%d"),
        "nb_marches": int(df_out["geo_name"].nunique()),
        "nb_lignes": int(len(df_out)),
        "years": sorted(int(y) for y in df_out["year"].dropna().unique()),
    }
    s3.put_object(
        Bucket=bucket, Key="metadata/run_manifest.json",
        Body=json.dumps(manifest, indent=2, ensure_ascii=False).encode(),
    )
    logger.info(f"  Manifeste : {manifest}")
    return df_out


# ===========================================================================
# ÉTAPE 5 — Table Athena (DDL)
# ===========================================================================

def step5_athena_table(athena_client, bucket: str, cleaned_prefix: str,
                       database: str, workgroup: str):
    """CREATE EXTERNAL TABLE + MSCK REPAIR TABLE."""
    logger.info("=" * 60)
    logger.info("ÉTAPE 5 — Table Athena")
    logger.info("=" * 60)

    location = f"s3://{bucket}/{cleaned_prefix}market_scores/"
    ddl = f"""
CREATE EXTERNAL TABLE IF NOT EXISTS {database}.market_scores (
    geo_name            STRING,
    is_residuel         BOOLEAN,
    valeur_unitaire     DOUBLE,
    momentum            DOUBLE,
    sensibilite_event   DOUBLE,
    resilience_covid    DOUBLE,
    score_composite     DOUBLE,
    nb_obs_valides      INT,
    nb_secret_stat      INT,
    nb_events_idf       DOUBLE,
    run_timestamp       STRING,
    dataset_version     STRING
)
PARTITIONED BY (year INT)
STORED AS PARQUET
LOCATION '{location}'
TBLPROPERTIES ('parquet.compression'='SNAPPY')
"""
    athena_execute(athena_client, ddl.strip(), database, workgroup)
    athena_execute(athena_client, f"MSCK REPAIR TABLE {database}.market_scores", database, workgroup)
    logger.info("  Table Athena prête.")


# ===========================================================================
# MAIN
# ===========================================================================

def main():
    t0 = time.time()
    logger.info("=" * 60)
    logger.info("DÉBUT — Choose Paris Feature Engineering")
    logger.info("=" * 60)

    args = get_job_args()
    bucket = args.get("S3_BUCKET")
    raw_prefix = args.get("RAW_PREFIX", "raw/")
    cleaned_prefix = args.get("CLEANED_PREFIX", "cleaned/")
    athena_db = args.get("ATHENA_DATABASE", "choose_paris_db")
    athena_wg = args.get("ATHENA_WORKGROUP", "choose-paris-wg")

    if not bucket:
        raise ValueError("--S3_BUCKET requis")

    logger.info(f"  Bucket={bucket}  raw={raw_prefix}  cleaned={cleaned_prefix}")

    s3 = boto3.client("s3")
    athena = boto3.client("athena")

    # --- Étape 1 : ATR ---
    try:
        df_atr = step1_ingest_atr(s3, bucket, raw_prefix)
    except FileNotFoundError as e:
        logger.error(f"FATAL Étape 1 : {e}")
        sys.exit(1)
    except Exception as e:
        logger.error(f"FATAL Étape 1 : {e}", exc_info=True)
        sys.exit(1)

    # --- Étape 2 : Événements ---
    try:
        df_events = step2_ingest_events(s3, bucket, raw_prefix)
    except FileNotFoundError as e:
        logger.error(f"Étape 2 échouée (fichier) : {e}")
        logger.warning("  Poursuite sans événements (densité=0)")
        df_events = pd.DataFrame({"year": range(2014, 2026), "nb_events_idf": 0})
    except Exception as e:
        logger.error(f"Étape 2 échouée : {e}", exc_info=True)
        logger.warning("  Poursuite sans événements (densité=0)")
        df_events = pd.DataFrame({"year": range(2014, 2026), "nb_events_idf": 0})

    # --- Étape 3 : COVID ---
    try:
        markets = df_atr["geo_name"].unique().tolist()
        df_covid = step3_covid_resilience(markets)
    except Exception as e:
        logger.error(f"Étape 3 échouée : {e}", exc_info=True)
        logger.warning("  Poursuite avec résilience=0.5 par défaut")
        df_covid = pd.DataFrame({
            "geo_name": df_atr["geo_name"].unique(),
            "resilience_covid_raw": 0.5,
        })

    # --- Étape 4 : Score + Parquet ---
    try:
        df_final = step4_join_score_write(df_atr, df_events, df_covid,
                                         s3, bucket, cleaned_prefix)
    except Exception as e:
        logger.error(f"FATAL Étape 4 : {e}", exc_info=True)
        sys.exit(1)

    # --- Étape 5 : Athena ---
    try:
        step5_athena_table(athena, bucket, cleaned_prefix, athena_db, athena_wg)
    except Exception as e:
        logger.error(f"Étape 5 échouée (non bloquant) : {e}", exc_info=True)
        logger.warning("  Parquet écrit mais table Athena non créée.")

    # --- Résumé ---
    elapsed = time.time() - t0
    logger.info("=" * 60)
    logger.info("FIN — Résumé")
    logger.info("=" * 60)
    logger.info(f"  Durée : {elapsed:.1f} s")
    logger.info(f"  Marchés : {df_final['geo_name'].nunique()}")
    logger.info(f"  Lignes : {len(df_final):,}")
    logger.info(f"  Années : {sorted(df_final['year'].unique().tolist())}")
    logger.info(f"  Score moyen : {df_final['score_composite'].mean():.3f}")
    last_yr = df_final["year"].max()
    top5 = (
        df_final[(df_final["year"] == last_yr) & (~df_final["is_residuel"])]
        .nlargest(5, "score_composite")[["geo_name", "score_composite"]]
    )
    logger.info("  Top 5 :")
    for _, r in top5.iterrows():
        logger.info(f"    {r['geo_name']} : {r['score_composite']:.3f}")
    logger.info("Job terminé avec succès.")


if __name__ == "__main__":
    main()
