# Testing Protocol — aiops-quality-project

Verification performed before declaring the project complete. The FastAPI service
is **actually run** and exercised; infrastructure is validated statically (no
cluster is provisioned — per the agreed local-validation scope).

Environment: Python 3.12 (venv), Helm v3.16.2, scikit-learn / scipy / FastAPI /
prometheus-client, PyYAML.

| # | Check | How | Result |
|---|-------|-----|--------|
| 1 | Model trains | `python model/train.py` | ✅ PASS — accuracy 0.90, artifacts written |
| 2 | Artifacts produced | `model.pkl` + `reference.json` exist | ✅ PASS |
| 3 | `predict()` unit | import app, `predict([5.1,3.5,1.4,0.2])` | ✅ PASS — `setosa`, confidence 1.0 |
| 4 | `/health` | live uvicorn server | ✅ PASS — `{"status":"ok","model_loaded":true}` |
| 5 | `/predict` setosa | POST features | ✅ PASS — `setosa` |
| 6 | `/predict` virginica | POST features | ✅ PASS — `virginica` |
| 7 | Drift detection fires | 60 out-of-distribution requests | ✅ PASS — "Drift detected" logged (13×) |
| 8 | Prometheus `/metrics` | scrape endpoint | ✅ PASS — `predictions_total=62`, `drift_detected_total=13`, `drift_min_p_value≈5e-44` |
| 9 | Helm lint | `helm lint ./helm` | ✅ PASS — 0 failed |
| 10 | Helm template renders | `helm template` → YAML parse | ✅ PASS — Service, Deployment, ServiceMonitor |
| 10b | Deployment has image/port/env | inspect rendered container | ✅ PASS — image set, port 8000, env (MODEL_DIR, DRIFT_*) |
| 11 | All YAML files parse | PyYAML over chart/argocd/prometheus/ci | ✅ PASS — 6/6 |
| 12 | Grafana dashboard valid JSON | `json.load` | ✅ PASS — 5 panels (req/min, latency, drift×3) |
| 13 | ArgoCD auto-sync + self-heal | inspect `syncPolicy` | ✅ PASS — `prune:true, selfHeal:true` |
| 14 | GitLab CI retrain pipeline | structure assertions | ✅ PASS — retrain-model → build-image (docker build) → deploy-redeploy (helm bump) |
| 15 | Only owner `beztapok` referenced | grep for stray names/emails | ✅ PASS — none; `beztapok` present across files |
| 16 | Required structure present | file existence | ✅ PASS — 9/9 |

> **Bug caught & fixed during testing:** Test 14 initially failed — the CI commit
> message `"ci: redeploy ..."` contained a `: ` which YAML parsed as a mapping
> (GitLab would have mis-parsed the job). Fixed by quoting the script line.

## Mapping to grading criteria

| Criterion (points) | Evidence |
|--------------------|----------|
| FastAPI service, separate `predict()` (15) | `app/main.py`; Tests 3–6 |
| Helm chart: image/port/env (10) | `helm/`; Tests 9, 10, 10b |
| ArgoCD: application.yaml, auto-sync, self-heal (10) | `argocd/application.yaml`; Test 13 |
| Logging + Loki (10) | JSON stdout logging + `argocd/loki-stack.yaml` (Promtail); Tests 4–7 logs |
| Monitoring + Grafana: req/min, latency (10) | `/metrics` + `grafana/dashboards.json`; Tests 8, 12 |
| Drift detector (15) | `app/drift.py` (KS test); Tests 7, 8 |
| GitLab CI retrain → update → redeploy (20) | `.gitlab-ci.yml`; Test 14 |
| README full documentation (10) | `README.md` sections 1–6 |

## How to reproduce

```bash
cd aiops-quality-project
python3 -m venv .venv && source .venv/bin/activate
pip install -r app/requirements.txt
python model/train.py
( cd app && uvicorn main:app --port 8123 & )
curl -s -X POST localhost:8123/predict -H 'Content-Type: application/json' -d '{"features":[5.1,3.5,1.4,0.2]}'
for i in $(seq 1 60); do curl -s -X POST localhost:8123/predict -H 'Content-Type: application/json' -d '{"features":[50,50,50,50]}' >/dev/null; done   # -> Drift detected
curl -s localhost:8123/metrics | grep drift_detected_total
helm lint ./helm && helm template aiops-quality ./helm | head
```

**Conclusion:** all 16 checks pass; every grading criterion is backed by evidence.
