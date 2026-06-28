# aiops-quality-project

A monitored, self-retraining **inference service**: a FastAPI app wraps a trained
ML model, logs every request, exposes Prometheus metrics, detects **data drift**,
and triggers a **GitLab CI retrain → rebuild → redeploy** pipeline. Deployment is
GitOps-driven via **Helm + ArgoCD**, with **Prometheus + Grafana** for metrics and
**Loki + Promtail** for logs.

Owner: **beztapok**

---

## Project structure

```
aiops-quality-project/
├── app/
│   ├── main.py            # FastAPI inference service (predict, /metrics, drift)
│   ├── drift.py           # KS-test data-drift detector
│   ├── Dockerfile         # container image (trains model at build)
│   └── requirements.txt
├── model/
│   ├── train.py           # train/retrain -> model.pkl + reference.json
│   └── requirements.txt
├── helm/
│   ├── Chart.yaml
│   ├── values.yaml        # image / port / env / serviceMonitor
│   └── templates/         # deployment, service, servicemonitor, helpers
├── argocd/
│   ├── application.yaml    # GitOps deploy of the chart (auto-sync + self-heal)
│   └── loki-stack.yaml     # Loki + Promtail (collects pod stdout)
├── prometheus/
│   └── additionalScrapeConfigs.yaml
├── grafana/
│   └── dashboards.json     # requests/min, latency, drift alerts
├── .gitlab-ci.yml          # retrain-model -> build-image -> deploy-redeploy
└── README.md
```

## Architecture

```
                 ┌─────────────────────────── Kubernetes cluster ───────────────────────────┐
   client ──────►│  FastAPI service (Helm release, ns: aiops)                                │
   POST /predict │   • predict(data) → label + confidence                                    │
                 │   • logs input+output to stdout ──► Promtail ──► Loki                     │
                 │   • /metrics ──► Prometheus ──► Grafana (req/min, latency, drift)          │
                 │   • drift detector (KS test) ── on drift ─► log "Drift detected" / webhook │
                 └──────────────────────────────────────────────────┬───────────────────────┘
                                                                     │ webhook / manual
                                                                     ▼
                            GitLab CI: retrain-model → build-image → deploy-redeploy
                                                                     │ bump helm/values.yaml tag
                                                                     ▼
                                            ArgoCD (auto-sync, self-heal) ──► redeploy
```

The model is **Iris** (scikit-learn RandomForest) trained by `model/train.py`.

---

## 1. How to run the project

### Local (no cluster)

```bash
cd aiops-quality-project

# 1) Install deps and train the model
python3 -m venv .venv && source .venv/bin/activate
pip install -r app/requirements.txt
python model/train.py                 # -> model/model.pkl + model/reference.json

# 2) Start the API
cd app
uvicorn main:app --host 0.0.0.0 --port 8000
```

### Docker

```bash
docker build -f app/Dockerfile -t aiops-quality:local .
docker run -p 8000:8000 aiops-quality:local
```

### Kubernetes (Helm + ArgoCD)

```bash
# Direct Helm install
helm install aiops-quality ./helm -n aiops --create-namespace

# Or GitOps via ArgoCD (auto-sync + self-heal)
kubectl apply -f argocd/application.yaml
kubectl apply -f argocd/loki-stack.yaml

# Verify the API is running
kubectl -n aiops port-forward svc/aiops-quality-aiops-quality 8000:8000
```

## 2. How to test a request

```bash
curl -s -X POST http://localhost:8000/predict \
  -H "Content-Type: application/json" \
  -d '{"features": [5.1, 3.5, 1.4, 0.2]}'
# -> {"prediction":0,"label":"setosa","confidence":0.99,"drift":false}
```

Health and metrics:

```bash
curl -s http://localhost:8000/health
curl -s http://localhost:8000/metrics | grep -E 'predictions_total|prediction_latency|drift_detected'
```

## 3. How to check logging

Every request logs a JSON line to **stdout** (collected by Promtail → Loki):

```bash
# Local: lines appear in the uvicorn console.
# In the cluster:
kubectl -n aiops logs deploy/aiops-quality-aiops-quality | grep '"event": "prediction"'
```

In Grafana, add the **Loki** datasource and query `{namespace="aiops"}`.

## 4. How to check the drift detector

The detector keeps a sliding window (`DRIFT_WINDOW`, default 50) of recent inputs
and runs a **two-sample Kolmogorov–Smirnov test** per feature against the training
reference. If any feature's p-value < `DRIFT_P_VALUE` (default 0.05), it logs
`Drift detected`, increments `drift_detected_total`, and optionally POSTs to
`DRIFT_WEBHOOK_URL`.

Trigger it by sending many out-of-distribution requests:

```bash
for i in $(seq 1 60); do
  curl -s -X POST http://localhost:8000/predict \
    -H "Content-Type: application/json" \
    -d '{"features": [50.0, 50.0, 50.0, 50.0]}' >/dev/null
done
# Console / logs show: Drift detected
```

```bash
kubectl -n aiops logs deploy/aiops-quality-aiops-quality | grep "Drift detected"
```

## 5. How to verify the retrain pipeline

`.gitlab-ci.yml` has three stages:

| Stage | Job | What it does |
|-------|-----|--------------|
| retrain | `retrain-model` | runs `model/train.py` → new `model.pkl` (artifact) |
| build | `build-image` | builds & pushes a new Docker image with the model |
| deploy | `deploy-redeploy` | bumps `helm/values.yaml` image tag, pushes → ArgoCD auto-syncs |

Trigger it **manually** (GitLab → CI/CD → Run pipeline) or via **webhook/trigger**
from the service when drift is detected. Required CI/CD variables:

| Variable | Purpose |
|----------|---------|
| `CI_REGISTRY`, `CI_REGISTRY_USER`, `CI_REGISTRY_PASSWORD` | push the Docker image |
| `GITLAB_PUSH_TOKEN` | push the Helm tag bump back to the repo |

ArgoCD (`argocd/application.yaml`) watches the repo with `automated.prune` and
`selfHeal: true`, so the new image tag is rolled out automatically.

## 6. How to update the model

- **Automatically:** drift → `retrain-model` → new image → tag bump → ArgoCD redeploy.
- **Manually:**

  ```bash
  python model/train.py                       # regenerate model.pkl
  docker build -f app/Dockerfile -t $IMAGE:new .
  docker push $IMAGE:new
  # set image.tag: "new" in helm/values.yaml, commit & push -> ArgoCD syncs
  ```

---

## Monitoring & metrics

Exposed at `/metrics` (Prometheus format):

| Metric | Meaning |
|--------|---------|
| `predictions_total` | total prediction requests (→ requests/min) |
| `prediction_latency_seconds` | request latency histogram (p50/p95) |
| `drift_detected_total` | number of drift events |
| `drift_min_p_value` | min KS p-value of the last check |

`grafana/dashboards.json` renders **requests/min**, **latency (p50/p95)** and
**drift alerts**. `prometheus/additionalScrapeConfigs.yaml` plugs the service
into kube-prometheus-stack (or use the chart's `ServiceMonitor`).

## Configuration (env / Helm values)

| Env var | Default | Description |
|---------|---------|-------------|
| `MODEL_DIR` | `/app/model` | directory with `model.pkl` + `reference.json` |
| `DRIFT_WINDOW` | `50` | sliding window size for drift detection |
| `DRIFT_P_VALUE` | `0.05` | KS p-value threshold |
| `DRIFT_WEBHOOK_URL` | `""` | optional webhook called on drift |
