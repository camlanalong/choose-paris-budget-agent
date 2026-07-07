"""
Choose Paris Budget Agent — Lambda Action Group
================================================
Expose 3 actions pour le Bedrock Agent :
  - get_score(marché, année)
  - simulate_reallocation(marché, delta_pct)
  - explain_score(marché)

Chaque action interroge Athena (choose_paris_db.market_scores) via boto3.

Runtime : Python 3.12 | Memory : 256 Mo | Timeout : 60 s
"""

import json
import time
import os
import logging
from typing import Any

import boto3

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
logger = logging.getLogger()
logger.setLevel(logging.INFO)

ATHENA_DATABASE = os.environ.get("ATHENA_DATABASE", "choose_paris_db")
ATHENA_WORKGROUP = os.environ.get("ATHENA_WORKGROUP", "choose-paris-wg")
CONFIDENCE_THRESHOLD = 3  # nb_secret_stat >= seuil -> confiance faible

athena_client = boto3.client("athena")

# Poids du score (aligné avec le Glue job)
WEIGHTS = {
    "valeur_unitaire": 0.35,
    "momentum": 0.25,
    "sensibilite_event": 0.20,
    "resilience_covid": 0.20,
}


# ===========================================================================
# UTILITAIRES ATHENA
# ===========================================================================

def query_athena(sql: str) -> list[dict]:
    """
    Exécute une requête Athena avec polling (max 25 s).
    Retourne une liste de dicts (une entrée par ligne résultat).
    """
    logger.info(f"Athena SQL: {sql[:200]}")
    resp = athena_client.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Database": ATHENA_DATABASE},
        WorkGroup=ATHENA_WORKGROUP,
    )
    qid = resp["QueryExecutionId"]

    # Polling
    for _ in range(25):
        status = athena_client.get_query_execution(QueryExecutionId=qid)
        state = status["QueryExecution"]["Status"]["State"]
        if state == "SUCCEEDED":
            break
        if state in ("FAILED", "CANCELLED"):
            reason = status["QueryExecution"]["Status"].get("StateChangeReason", "?")
            raise RuntimeError(f"Athena {state}: {reason}")
        time.sleep(1)
    else:
        raise TimeoutError(f"Athena timeout 25s (qid={qid})")

    # Récupérer les résultats
    results = athena_client.get_query_results(QueryExecutionId=qid)
    rows = results["ResultSet"]["Rows"]
    if len(rows) < 2:
        return []

    # Première ligne = header
    headers = [col["VarCharValue"] for col in rows[0]["Data"]]
    output = []
    for row in rows[1:]:
        values = [col.get("VarCharValue", "") for col in row["Data"]]
        output.append(dict(zip(headers, values)))

    return output


def safe_float(val: Any, default: float = 0.0) -> float:
    """Conversion sûre en float."""
    try:
        return float(val)
    except (ValueError, TypeError):
        return default


# ===========================================================================
# ACTION 1 : get_score
# ===========================================================================

def action_get_score(marche: str, annee: int = None) -> dict:
    """
    Retourne le score composite + décomposition + confiance pour un marché.
    Si année non spécifiée, prend la plus récente.
    """
    if annee:
        sql = f"""
            SELECT * FROM market_scores
            WHERE geo_name = '{marche}' AND year = {annee}
              AND is_residuel = false
            LIMIT 1
        """
    else:
        sql = f"""
            SELECT * FROM market_scores
            WHERE geo_name = '{marche}'
              AND is_residuel = false
              AND year = (SELECT MAX(year) FROM market_scores WHERE geo_name = '{marche}')
            LIMIT 1
        """

    rows = query_athena(sql)
    if not rows:
        return {
            "error": f"Aucune donnée trouvée pour le marché '{marche}'.",
            "suggestion": "Vérifiez l'orthographe du pays (ex: 'Allemagne', 'États-Unis', 'Corée du Sud').",
        }

    r = rows[0]
    nb_secret = int(safe_float(r.get("nb_secret_stat", 0)))
    confiance = "faible" if nb_secret >= CONFIDENCE_THRESHOLD else "haute"

    return {
        "marche": marche,
        "annee": int(safe_float(r.get("year", annee or 0))),
        "score_composite": round(safe_float(r.get("score_composite")), 4),
        "composantes": {
            "valeur_unitaire": round(safe_float(r.get("valeur_unitaire")), 4),
            "momentum": round(safe_float(r.get("momentum")), 4),
            "sensibilite_event": round(safe_float(r.get("sensibilite_event")), 4),
            "resilience_covid": round(safe_float(r.get("resilience_covid")), 4),
        },
        "poids": WEIGHTS,
        "nb_obs_valides": int(safe_float(r.get("nb_obs_valides", 0))),
        "nb_secret_stat": nb_secret,
        "confiance": confiance,
        "avertissement_confiance": (
            f"Confiance FAIBLE : {nb_secret} observations masquées par le secret statistique. "
            "Les résultats pour ce marché sont à interpréter avec prudence."
            if confiance == "faible" else None
        ),
        "run_timestamp": r.get("run_timestamp", ""),
    }


# ===========================================================================
# ACTION 2 : simulate_reallocation
# ===========================================================================

def action_simulate_reallocation(marche: str, delta_pct: float) -> dict:
    """
    Simule l'effet d'une variation budgétaire sur le score.
    Tient compte du rendement décroissant si momentum déjà faible.
    """
    # Récupérer le score actuel
    current = action_get_score(marche)
    if "error" in current:
        return current

    score_actuel = current["score_composite"]
    momentum = current["composantes"]["momentum"]
    valeur_u = current["composantes"]["valeur_unitaire"]

    # Modèle d'élasticité avec rendement décroissant
    # Hypothèse : le budget agit principalement sur le momentum
    # Élasticité de base = 0.3 (1% budget -> 0.3% score)
    elasticite_base = 0.30

    # Rendement décroissant : si momentum déjà élevé (>0.7), l'élasticité diminue
    # Facteur d'atténuation = 1 - momentum^2 (entre 0.01 et 1.0)
    attenuation = max(0.1, 1.0 - momentum ** 2)

    # Effet plafonné à ±30% du score actuel
    elasticite_effective = elasticite_base * attenuation
    delta_score_raw = score_actuel * (delta_pct / 100.0) * elasticite_effective
    delta_score = max(-0.30 * score_actuel, min(0.30 * score_actuel, delta_score_raw))
    score_projete = max(0.0, min(1.0, score_actuel + delta_score))

    # Identifier le facteur dominant dans l'évolution
    if momentum > 0.7:
        facteur_limitant = "momentum élevé (rendement décroissant)"
    elif valeur_u < 0.3:
        facteur_limitant = "valeur unitaire faible (marge de progression)"
    else:
        facteur_limitant = "aucun facteur limitant majeur"

    return {
        "marche": marche,
        "delta_pct": delta_pct,
        "score_actuel": round(score_actuel, 4),
        "score_projete": round(score_projete, 4),
        "delta_score": round(delta_score, 4),
        "elasticite_effective": round(elasticite_effective, 4),
        "rendement_decroissant": momentum > 0.7,
        "facteur_limitant": facteur_limitant,
        "confiance": current["confiance"],
        "disclaimer": (
            "IMPORTANT : Cette projection est basée sur un PROXY corrélationnel. "
            "L'élasticité budget→arrivées n'est PAS causalement démontrée "
            "(absence de données d'expérimentation contrôlée). "
            "Le rendement décroissant est modélisé par atténuation du momentum."
        ),
    }


# ===========================================================================
# ACTION 3 : explain_score
# ===========================================================================

def action_explain_score(marche: str) -> dict:
    """
    Retourne la justification textuelle détaillée des 4 facteurs du score.
    """
    current = action_get_score(marche)
    if "error" in current:
        return current

    comp = current["composantes"]
    nb_secret = current["nb_secret_stat"]

    decomposition = [
        {
            "facteur": "valeur_unitaire",
            "valeur_normalisee": comp["valeur_unitaire"],
            "poids": WEIGHTS["valeur_unitaire"],
            "contribution": round(comp["valeur_unitaire"] * WEIGHTS["valeur_unitaire"], 4),
            "formule": "mean(value) par (year, geo_name) après exclusion secret_stat, normalisé min-max",
            "source": "ATR 2014-2025, geo_level='Marche_Emetteur'",
            "periode": "Moyenne toutes années disponibles",
            "interpretation": _interpret_level(comp["valeur_unitaire"], "valeur unitaire"),
        },
        {
            "facteur": "momentum",
            "valeur_normalisee": comp["momentum"],
            "poids": WEIGHTS["momentum"],
            "contribution": round(comp["momentum"] * WEIGHTS["momentum"], 4),
            "formule": "log(1 + max(0, growth_YoY)), normalisé min-max",
            "source": "ATR 2014-2025, variation inter-annuelle",
            "periode": "YoY glissant",
            "interpretation": _interpret_level(comp["momentum"], "dynamique de croissance"),
        },
        {
            "facteur": "sensibilite_event",
            "valeur_normalisee": comp["sensibilite_event"],
            "poids": WEIGHTS["sensibilite_event"],
            "contribution": round(comp["sensibilite_event"] * WEIGHTS["sensibilite_event"], 4),
            "formule": "produit(delta_events_IDF × delta_valeur), normalisé min-max",
            "source": "Événements publics CIBUL (Île-de-France) × ATR",
            "periode": "2014-2025, filtré concerts/festivals/salons/sport",
            "interpretation": _interpret_level(comp["sensibilite_event"], "réactivité aux événements"),
        },
        {
            "facteur": "resilience_covid",
            "valeur_normalisee": comp["resilience_covid"],
            "poids": WEIGHTS["resilience_covid"],
            "contribution": round(comp["resilience_covid"] * WEIGHTS["resilience_covid"], 4),
            "formule": "Proxy via couverture données COVID (MCP/REST data.gouv.fr), normalisé",
            "source": "MCP data.gouv.fr ou API REST data.gouv.fr (fallback)",
            "periode": "Post-2020",
            "interpretation": _interpret_level(comp["resilience_covid"], "reprise post-COVID"),
        },
    ]

    return {
        "marche": marche,
        "score_composite": current["score_composite"],
        "decomposition": decomposition,
        "confiance": current["confiance"],
        "avertissement": (
            f"Attention : {nb_secret} valeurs masquées par le secret statistique. "
            "La fiabilité du score est réduite pour ce marché."
            if nb_secret >= CONFIDENCE_THRESHOLD else
            "Bonne couverture statistique pour ce marché."
        ),
        "methodologie": (
            "Le score est un PROXY d'incrémentalité basé sur des corrélations observées. "
            "Il ne constitue pas une preuve de causalité. Aucune donnée d'expérimentation "
            "contrôlée n'est disponible pour valider l'élasticité budget→résultat."
        ),
    }


def _interpret_level(value: float, label: str) -> str:
    """Génère une interprétation textuelle du niveau d'un facteur."""
    if value >= 0.75:
        return f"{label.capitalize()} très élevé(e) — ce marché se distingue fortement sur ce critère."
    elif value >= 0.5:
        return f"{label.capitalize()} au-dessus de la médiane — potentiel significatif."
    elif value >= 0.25:
        return f"{label.capitalize()} modéré(e) — marge de progression identifiée."
    else:
        return f"{label.capitalize()} faible — ce facteur pénalise le score global."


# ===========================================================================
# HANDLER LAMBDA (format Bedrock Agent Action Group)
# ===========================================================================

def lambda_handler(event, context):
    """
    Point d'entrée Lambda pour le Bedrock Agent Action Group.
    Le format d'entrée suit la spécification Bedrock Agent :
    {
        "actionGroup": "...",
        "apiPath": "/get_score" | "/simulate_reallocation" | "/explain_score",
        "httpMethod": "POST",
        "parameters": [...],
        "requestBody": { "content": { "application/json": { "properties": [...] } } }
    }
    """
    logger.info(f"Event reçu : {json.dumps(event, default=str)[:500]}")

    api_path = event.get("apiPath", "")
    parameters = _extract_parameters(event)

    logger.info(f"Action: {api_path} | Params: {parameters}")

    try:
        if api_path == "/get_score":
            marche = parameters.get("marche", "")
            annee = int(parameters["annee"]) if parameters.get("annee") else None
            result = action_get_score(marche, annee)

        elif api_path == "/simulate_reallocation":
            marche = parameters.get("marche", "")
            delta_pct = float(parameters.get("delta_pct", 0))
            result = action_simulate_reallocation(marche, delta_pct)

        elif api_path == "/explain_score":
            marche = parameters.get("marche", "")
            result = action_explain_score(marche)

        else:
            result = {"error": f"Action inconnue : {api_path}"}

    except Exception as e:
        logger.error(f"Erreur action {api_path}: {e}", exc_info=True)
        result = {"error": str(e)}

    # Format de réponse Bedrock Agent
    response = {
        "messageVersion": "1.0",
        "response": {
            "actionGroup": event.get("actionGroup", "budget-arbitrage-actions"),
            "apiPath": api_path,
            "httpMethod": event.get("httpMethod", "POST"),
            "httpStatusCode": 200 if "error" not in result else 400,
            "responseBody": {
                "application/json": {
                    "body": json.dumps(result, ensure_ascii=False, default=str),
                },
            },
        },
    }

    logger.info(f"Réponse : {json.dumps(response, default=str)[:500]}")
    return response


def _extract_parameters(event: dict) -> dict:
    """Extrait les paramètres depuis le format Bedrock Agent."""
    params = {}

    # Paramètres de path/query
    for p in event.get("parameters", []):
        params[p["name"]] = p["value"]

    # Paramètres du body
    body = event.get("requestBody", {}).get("content", {}).get(
        "application/json", {}
    ).get("properties", [])
    for prop in body:
        params[prop["name"]] = prop["value"]

    return params
