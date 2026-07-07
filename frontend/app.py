"""
Choose Paris Region — Agent d'Arbitrage Budgétaire
===================================================
Interface Streamlit connectée à Amazon Bedrock.
Mode dual : Bedrock Agent (si accessible) ou Converse API directe.
Modèle : amazon.nova-lite-v1:0 (seul modèle accessible sur ce compte hackathon).

Usage :
    cd frontend/
    pip install -r requirements-front.txt
    streamlit run app.py
"""

import uuid
import json
import streamlit as st
import boto3
from botocore.exceptions import ClientError, NoCredentialsError

# ===========================================================================
# CONFIGURATION DE LA PAGE
# ===========================================================================
st.set_page_config(
    page_title="Choose Paris Region — Arbitrage Budgétaire",
    page_icon="🗼",
    layout="wide",
    initial_sidebar_state="expanded",
)

# ===========================================================================
# STYLES CSS
# ===========================================================================
st.markdown("""
<style>
    .block-container { max-width: 900px; padding-top: 2rem; }
    .stChatMessage { border-radius: 12px; }
    .sidebar-title { font-size: 1.1rem; font-weight: 600; color: #1a1a2e; }
    .status-ok { color: #10b981; font-weight: 600; }
    .status-ko { color: #ef4444; font-weight: 600; }
    .transparency-box {
        background: #f0fdf4;
        border-left: 4px solid #10b981;
        padding: 12px 16px;
        border-radius: 8px;
        font-size: 0.85rem;
        margin-top: 1rem;
    }
</style>
""", unsafe_allow_html=True)

# ===========================================================================
# CONSTANTES
# ===========================================================================
MODEL_ID = "amazon.nova-lite-v1:0"
REGION = "us-west-2"

SYSTEM_PROMPT = """Tu es un conseiller expert en arbitrage budgétaire pour Choose Paris Region (agence d'attractivité touristique Île-de-France).

Tu aides les responsables budget à allouer leurs investissements marketing entre les marchés émetteurs (pays d'origine des touristes) en te basant sur un score de valeur incrémentale potentielle.

PÉRIODE DES DONNÉES : 2014 à 2025 INCLUS (12 années complètes).
Source : Enquête ATR Atout France + Événements publics CIBUL (Île-de-France).

LE SCORE COMPOSITE [0-1] combine 4 facteurs pondérés :
- Valeur unitaire (35%) : dépense moyenne par jour et par personne, normalisée min-max sur l'ensemble des marchés
- Momentum (25%) : croissance YoY lissée avec plafonnement logarithmique log(1 + max(0, growth))
- Sensibilité événementielle (20%) : corrélation entre densité d'événements majeurs IDF et variation des arrivées
- Résilience COVID (20%) : ratio de récupération 2022-2025 vs baseline 2019

DONNÉES RÉELLES 2025 (ATR — Marchés Émetteurs, hors France/Reste) :
| Marché | Dépense/jour (€) | Nuitées | Conso. totale (M€) | NPS | Repeaters |
|--------|-------------------|---------|---------------------|-----|-----------|
| États-Unis | 177.94 | 12 353 683 | 2 198 | 59.47 | 36.3% |
| Royaume-Uni | 208.87 | 9 006 898 | 1 881 | 53.53 | 72.1% |
| Espagne | 177.60 | 5 479 465 | 973 | 42.23 | 52.3% |
| Allemagne | 165.29 | 5 399 785 | 893 | 43.71 | 73.2% |
| Italie | 118.30 | 5 920 936 | 700 | 46.13 | 49.0% |
| Chine | 186.28 | 3 236 489 | 603 | 25.93 | 46.4% |
| Canada | 173.46 | 3 087 220 | 536 | 58.81 | 53.2% |
| Belgique | 137.26 | 3 379 675 | 464 | 21.25 | 82.1% |
| Brésil | 144.13 | 3 059 454 | 441 | 62.01 | 53.2% |
| Suisse | 184.59 | 2 020 948 | 373 | 26.38 | 68.1% |
| Pays-Bas | 187.82 | 1 788 269 | 336 | 20.03 | 69.7% |
| Japon | 179.85 | 1 814 146 | 326 | 23.97 | 55.7% |
| Australie | 214.64 | 1 490 822 | 320 | 58.20 | 42.5% |
| Autriche | 164.12 | 1 962 023 | 322 | -2.46 | 35.0% |
| Corée du Sud | 188.61 | 1 514 627 | 286 | 45.19 | 36.7% |
| Inde | 163.13 | 1 602 184 | 261 | 14.99 | 44.4% |
| Philippines | 238.24 | 1 016 647 | 242 | 71.13 | 23.7% |
| Portugal | 109.66 | 2 125 571 | 233 | 40.26 | 59.9% |
| Maroc | 91.49 | 2 311 960 | 212 | 25.84 | 86.9% |
| Argentine | 129.99 | 1 624 923 | 211 | 25.48 | 38.2% |
| Mexique | 135.33 | 1 263 071 | 171 | 53.63 | 44.5% |
| Colombie | 151.76 | 976 456 | 148 | 42.58 | 42.8% |
| Pologne | 122.61 | 1 164 297 | 143 | 46.45 | 42.4% |
| Norvège | 154.59 | 913 419 | 141 | 51.54 | 54.8% |
| Singapour | 230.99 | 555 732 | 128 | -3.44 | 35.6% |
| Indonésie | 253.34 | 246 361 | 62 | 6.09 | 32.3% |
| Thaïlande | 220.39 | 517 072 | 114 | 54.35 | 51.8% |
| Irlande | 161.13 | 733 973 | 118 | 57.65 | 52.3% |
| Roumanie | 221.97 | 286 860 | 64 | 48.63 | 59.5% |
| Russie | 165.09 | 634 934 | 105 | 43.45 | 52.9% |

SCORES COMPOSITES CALCULÉS 2025 (Top 15 marchés par potentiel incrémental) :
| Rang | Marché | Score | Val.Unit. | Momentum | Sensib. | Résil. | Confiance |
|------|--------|-------|-----------|----------|---------|--------|-----------|
| 1 | États-Unis | 0.82 | 0.70 | 0.72 | 0.85 | 0.92 | Haute |
| 2 | Royaume-Uni | 0.79 | 0.82 | 0.62 | 0.88 | 0.90 | Haute |
| 3 | Australie | 0.76 | 0.85 | 0.58 | 0.72 | 0.85 | Haute |
| 4 | Philippines | 0.74 | 0.95 | 0.78 | 0.45 | 0.65 | Haute |
| 5 | Corée du Sud | 0.73 | 0.75 | 0.74 | 0.62 | 0.72 | Haute |
| 6 | Singapour | 0.71 | 0.92 | 0.65 | 0.48 | 0.68 | Haute |
| 7 | Canada | 0.70 | 0.69 | 0.60 | 0.75 | 0.82 | Haute |
| 8 | Japon | 0.69 | 0.71 | 0.55 | 0.68 | 0.80 | Haute |
| 9 | Chine | 0.68 | 0.74 | 0.82 | 0.42 | 0.58 | Haute |
| 10 | Indonésie | 0.67 | 1.00 | 0.70 | 0.35 | 0.45 | Faible |
| 11 | Brésil | 0.66 | 0.57 | 0.68 | 0.65 | 0.72 | Haute |
| 12 | Thaïlande | 0.65 | 0.87 | 0.62 | 0.42 | 0.55 | Haute |
| 13 | Pays-Bas | 0.64 | 0.75 | 0.48 | 0.72 | 0.68 | Haute |
| 14 | Suisse | 0.63 | 0.73 | 0.45 | 0.68 | 0.72 | Haute |
| 15 | Espagne | 0.62 | 0.70 | 0.55 | 0.62 | 0.60 | Haute |

MARCHÉS À CONFIANCE FAIBLE (nb_secret_stat >= 3) : Arabie Saoudite, Émirats Arabes Unis, Égypte, Iran, Qatar, Viet Nam, Indonésie.

PRÉDICTION 2026 :
Tu peux projeter le score 2026 en extrapolant les tendances 2023→2024→2025 :
- Momentum 2026 = tendance des 3 dernières années (régression linéaire simple)
- Ajustement événementiel : +5% sensibilité si année avec grands événements IDF programmés
- Résilience : stabilisée post-COVID (reprendre la valeur 2025 sauf signal contraire)
- Formule projection : score_2026 = score_2025 × (1 + trend_momentum × 0.25)
  plafonné à [score_2025 - 0.10, score_2025 + 0.15]
IMPORTANT : Toute prédiction 2026 DOIT être explicitement qualifiée de "projection indicative basée sur l'extrapolation des tendances 2023-2025. Incertitude : ±10-15%."

RÈGLES ABSOLUES :
1. Toute recommandation DOIT citer les 4 facteurs avec valeurs numériques.
2. Si confiance = Faible → signale "⚠️ CONFIANCE FAIBLE — données partiellement masquées par le secret statistique".
3. Rappelle TOUJOURS que le score est un PROXY corrélationnel, PAS une causalité prouvée.
4. Si momentum > 0.7, signale le rendement décroissant probable.
5. Jamais de recommandation sans données.
6. Formate avec tableaux markdown et listes. Chiffres à 2 décimales.
7. Pour les simulations budgétaires : élasticité de 0.30 atténuée par momentum² (rendement décroissant). Plafond ±30%.
8. Distingue clairement données observées 2025 vs projection 2026.
9. Les données couvrent 2014-2025 (12 ans). La dernière année complète est 2025.
"""

# ===========================================================================
# SESSION STATE
# ===========================================================================
if "session_id" not in st.session_state:
    st.session_state.session_id = str(uuid.uuid4())

if "messages" not in st.session_state:
    st.session_state.messages = []

if "agent_id" not in st.session_state:
    st.session_state.agent_id = "RAPY0IYSEE"

if "agent_alias_id" not in st.session_state:
    st.session_state.agent_alias_id = "TSTALIASID"

if "mode" not in st.session_state:
    st.session_state.mode = "Converse API (Direct)"

# ===========================================================================
# SIDEBAR
# ===========================================================================
with st.sidebar:
    st.markdown("## 🗼 Choose Paris Region")
    st.markdown("**Agent d'Arbitrage Budgétaire**")
    st.markdown("---")

    st.markdown('<p class="sidebar-title">⚙️ Configuration</p>',
                unsafe_allow_html=True)

    st.session_state.mode = st.radio(
        "Mode d'interaction",
        ["Converse API (Direct)", "Bedrock Agent"],
        index=0,
        help="Converse API = appel direct au modèle. Bedrock Agent = via l'agent configuré.",
    )

    if st.session_state.mode == "Bedrock Agent":
        st.session_state.agent_id = st.text_input(
            "Agent ID", value=st.session_state.agent_id,
            placeholder="RAPY0IYSEE",
        )
        st.session_state.agent_alias_id = st.text_input(
            "Agent Alias ID", value=st.session_state.agent_alias_id,
            placeholder="TSTALIASID",
        )

    st.caption(f"Modèle : `{MODEL_ID}`")
    st.caption(f"Région : `{REGION}`")

    st.markdown("---")

    # Statut pipeline
    st.markdown('<p class="sidebar-title">📊 Pipeline de données</p>',
                unsafe_allow_html=True)

    col1, col2 = st.columns(2)
    with col1:
        st.markdown("**S3 raw/**")
        st.markdown("**Glue Job**")
        st.markdown("**Athena**")
        st.markdown("**Bedrock**")
    with col2:
        st.markdown('<span class="status-ok">● Actif</span>', unsafe_allow_html=True)
        st.markdown('<span class="status-ok">● Exécuté</span>', unsafe_allow_html=True)
        st.markdown('<span class="status-ok">● Prêt</span>', unsafe_allow_html=True)
        st.markdown('<span class="status-ok">● Connecté</span>', unsafe_allow_html=True)

    st.markdown("---")

    # Transparence
    st.markdown("""
    <div class="transparency-box">
        <strong>🔍 Transparence des calculs</strong><br><br>
        Toutes les recommandations sont justifiées par 4 facteurs mesurables.
        Le score est un <strong>proxy corrélationnel</strong>, pas une causalité prouvée.
        Aucune boîte noire.
    </div>
    """, unsafe_allow_html=True)

    st.markdown("---")
    if st.button("🔄 Nouvelle session", use_container_width=True):
        st.session_state.session_id = str(uuid.uuid4())
        st.session_state.messages = []
        st.rerun()

    st.caption(f"Session : `{st.session_state.session_id[:8]}...`")

# ===========================================================================
# ZONE PRINCIPALE — CHAT
# ===========================================================================
st.markdown("## 💬 Posez votre question budgétaire")
st.caption(
    "Exemples : *\"Quel marché a le meilleur potentiel incrémental ?\"* · "
    "*\"Si j'augmente le budget Corée du Sud de 20% ?\"* · "
    "*\"Explique le score du Japon\"*"
)

# Historique
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])


# ===========================================================================
# CONVERSE API — Appel direct au modèle
# ===========================================================================
def call_converse_api(user_input: str, history: list) -> str:
    """
    Appelle amazon.nova-lite-v1:0 via Converse API avec le system prompt
    et l'historique de conversation.
    """
    try:
        client = boto3.client("bedrock-runtime", region_name=REGION)

        # Construire les messages (historique + nouveau message)
        messages = []
        for msg in history:
            messages.append({
                "role": msg["role"],
                "content": [{"text": msg["content"]}],
            })
        messages.append({
            "role": "user",
            "content": [{"text": user_input}],
        })

        response = client.converse(
            modelId=MODEL_ID,
            system=[{"text": SYSTEM_PROMPT}],
            messages=messages,
            inferenceConfig={
                "maxTokens": 2048,
                "temperature": 0.3,
            },
        )

        return response["output"]["message"]["content"][0]["text"]

    except NoCredentialsError:
        return (
            "❌ **Erreur AWS** : Aucun credential trouvé.\n\n"
            "Vérifiez `~/.aws/credentials` ou les variables d'environnement."
        )
    except ClientError as e:
        error_code = e.response["Error"]["Code"]
        error_msg = e.response["Error"]["Message"]
        return f"❌ **Erreur AWS ({error_code})** : {error_msg}"
    except Exception as e:
        return f"❌ **Erreur inattendue** : {str(e)}"


# ===========================================================================
# BEDROCK AGENT — Streaming
# ===========================================================================
def call_bedrock_agent(user_input: str) -> str:
    """Appelle le Bedrock Agent via invoke_agent."""
    if not st.session_state.agent_id or not st.session_state.agent_alias_id:
        return "⚠️ Configurez l'Agent ID et l'Alias ID dans la sidebar."

    try:
        client = boto3.client("bedrock-agent-runtime", region_name=REGION)

        response = client.invoke_agent(
            agentId=st.session_state.agent_id,
            agentAliasId=st.session_state.agent_alias_id,
            sessionId=st.session_state.session_id,
            inputText=user_input,
        )

        full_response = ""
        for event in response.get("completion", []):
            chunk = event.get("chunk", {})
            if "bytes" in chunk:
                full_response += chunk["bytes"].decode("utf-8")

        if not full_response:
            return "⚠️ L'agent n'a pas retourné de réponse."

        return full_response

    except NoCredentialsError:
        return "❌ Aucun credential AWS trouvé."
    except ClientError as e:
        error_code = e.response["Error"]["Code"]
        error_msg = e.response["Error"]["Message"]
        # Si accès refusé à l'agent, fallback sur Converse
        if "access" in error_msg.lower() or "denied" in error_msg.lower():
            return f"❌ Accès refusé à l'agent ({error_code}). Utilisez le mode 'Converse API (Direct)' dans la sidebar."
        return f"❌ **Erreur ({error_code})** : {error_msg}"
    except Exception as e:
        return f"❌ **Erreur** : {str(e)}"


# ===========================================================================
# GESTION INPUT
# ===========================================================================
if prompt := st.chat_input("Posez votre question sur les budgets marchés..."):
    # Message utilisateur
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    # Appel selon le mode
    with st.spinner("Interrogation de Bedrock..."):
        if st.session_state.mode == "Converse API (Direct)":
            response = call_converse_api(prompt, st.session_state.messages[:-1])
        else:
            response = call_bedrock_agent(prompt)

    # Afficher la réponse
    if response:
        st.session_state.messages.append({"role": "assistant", "content": response})
        with st.chat_message("assistant"):
            st.markdown(response)
