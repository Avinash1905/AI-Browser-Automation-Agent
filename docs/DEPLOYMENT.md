# Deployment Guide

## Local Development

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
```

Frontend console:

```bash
cd frontend
npm install
npm test
npm run dev
```

## Docker Compose

```bash
docker compose -f infra/docker-compose.yml up --build
```

Verify health:

```bash
curl http://127.0.0.1:8000/health
curl http://127.0.0.1:8000/ready
```

## Kubernetes & Helm

Apply the baseline manifest:

```bash
kubectl apply -f infra/k8s/deployment.yaml
```

Customize replicas, environment variables, resource limits, and autoscaling using `infra/helm/values.yaml`. Apply database schema migrations from `infra/sql/001_schema.sql` before routing production traffic.

## Key Environment Variables

| Variable | Default | Description |
| --- | --- | --- |
| `AIBA_ENV` | `development` | Runtime environment (`development`, `staging`, `production`, `test`) |
| `AIBA_LOG_LEVEL` | `INFO` | Logging verbosity |
| `AIBA_JSON_LOGS` | `false` | Emit structured JSON logs |
| `AIBA_BROWSER_HEADLESS` | `true` | Run browsers headlessly |
| `AIBA_AGENT_MAX_STEPS` | `50` | Maximum steps per automation task |
| `AIBA_AGENT_SELF_HEAL_THRESHOLD` | `0.65` | Minimum confidence for self-healing matches |
