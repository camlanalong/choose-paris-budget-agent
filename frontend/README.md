# Frontend — Agent d'Arbitrage Budgétaire

Interface Streamlit connectée à Amazon Bedrock Agent.

---

## Installation & Lancement

```bash
# 1. Se placer dans le dossier frontend
cd choose-paris-budget-agent/frontend/

# 2. Créer un environnement virtuel (recommandé)
python3 -m venv .venv
source .venv/bin/activate

# 3. Installer les dépendances
pip install -r requirements-front.txt

# 4. Vérifier que les credentials AWS sont configurés
aws sts get-caller-identity

# 5. Lancer l'application
streamlit run app.py
```

L'application s'ouvre sur `http://localhost:8501`.

---

## Configuration (jour de soutenance)

1. Dans la **sidebar**, renseigner :
   - **Agent ID** : l'ID retourné par `scripts/create_bedrock_agent.sh`
   - **Agent Alias ID** : `TSTALIASID` (alias draft) ou l'alias créé manuellement

2. Vérifier que la pipeline est opérationnelle :
   - Les données sont dans S3 raw/
   - Le Glue job a été exécuté (`aws glue start-job-run --job-name choose-paris-glue-feature-engineering`)
   - La table Athena `choose_paris_db.market_scores` est requêtable

---

## Questions types à démontrer

| Question | Action déclenchée |
|----------|-------------------|
| "Quel marché a le meilleur potentiel incrémental ?" | `get_score` (top N) |
| "Explique le score du Japon" | `explain_score` |
| "Si j'augmente le budget Corée du Sud de 20% ?" | `simulate_reallocation` |
| "Compare l'Allemagne et les États-Unis" | `get_score` × 2 |

---

## Prérequis AWS

- Credentials configurés (`aws configure` ou variables d'environnement)
- Rôle avec permission `bedrock:InvokeAgent` sur l'agent déployé
- L'agent Bedrock doit être en état **Prepared** (pas DRAFT non préparé)
