"""FastAPI inference service for the aiops-quality-project.

Responsibilities:
  * load the trained model (``model.pkl``) at startup;
  * expose ``predict(data)`` returning a prediction;
  * log every request (input + output) to stdout as JSON, so Promtail/Loki can
    collect it;
  * expose Prometheus metrics (request count, latency, drift events) at
    ``/metrics``;
  * run a data-drift check on incoming features and, on drift, log
    "Drift detected" and (optionally) call a webhook.

Author: beztapok
"""

import json
import logging
import os
import sys
import time
from typing import List, Optional

import joblib
import requests
from fastapi import FastAPI
from fastapi.responses import PlainTextResponse
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    Counter,
    Gauge,
    Histogram,
    generate_latest,
)
from pydantic import BaseModel

from drift import DriftDetector

# ---------------------------------------------------------------------------
# Configuration (all overridable via environment / Helm values)
# ---------------------------------------------------------------------------
MODEL_DIR = os.environ.get("MODEL_DIR", os.path.join(os.path.dirname(__file__), "..", "model"))
MODEL_PATH = os.environ.get("MODEL_PATH", os.path.join(MODEL_DIR, "model.pkl"))
REFERENCE_PATH = os.environ.get("REFERENCE_PATH", os.path.join(MODEL_DIR, "reference.json"))
DRIFT_WINDOW = int(os.environ.get("DRIFT_WINDOW", "50"))
DRIFT_P_VALUE = float(os.environ.get("DRIFT_P_VALUE", "0.05"))
DRIFT_WEBHOOK_URL = os.environ.get("DRIFT_WEBHOOK_URL", "")

# ---------------------------------------------------------------------------
# Structured stdout logging (collected by Promtail -> Loki)
# ---------------------------------------------------------------------------
logging.basicConfig(stream=sys.stdout, level=logging.INFO, format="%(message)s")
logger = logging.getLogger("aiops-inference")


def log_json(event: str, **fields):
    logger.info(json.dumps({"event": event, **fields}))


# ---------------------------------------------------------------------------
# Prometheus metrics
# ---------------------------------------------------------------------------
PREDICTIONS_TOTAL = Counter("predictions_total", "Total number of prediction requests")
PREDICTION_LATENCY = Histogram("prediction_latency_seconds", "Prediction request latency in seconds")
DRIFT_TOTAL = Counter("drift_detected_total", "Number of times data drift was detected")
DRIFT_MIN_P_VALUE = Gauge("drift_min_p_value", "Minimum KS p-value across features in the last check")

# ---------------------------------------------------------------------------
# Model + drift detector (loaded at startup)
# ---------------------------------------------------------------------------
app = FastAPI(title="aiops-quality-project inference", version="1.0.0")

model = None
detector: Optional[DriftDetector] = None
target_names: List[str] = []
feature_names: List[str] = []


def load_artifacts():
    """Load the model and drift reference into module globals."""
    global model, detector, target_names, feature_names

    log_json("loading_model", path=MODEL_PATH)
    model = joblib.load(MODEL_PATH)

    with open(REFERENCE_PATH) as f:
        reference = json.load(f)
    feature_names = reference.get("feature_names", [])
    target_names = reference.get("target_names", [])
    detector = DriftDetector(
        reference_features=reference["features"],
        feature_names=feature_names,
        window_size=DRIFT_WINDOW,
        p_value_threshold=DRIFT_P_VALUE,
    )
    log_json("model_loaded", features=feature_names, classes=target_names)


def predict(data: List[float]) -> dict:
    """Run inference on a single feature vector and return the prediction."""
    pred = model.predict([data])[0]
    label = target_names[int(pred)] if target_names else str(pred)
    result = {"prediction": int(pred), "label": label}
    if hasattr(model, "predict_proba"):
        proba = model.predict_proba([data])[0]
        result["confidence"] = float(max(proba))
    return result


def run_drift_check(features: List[float]) -> dict:
    """Feed an observation to the detector and act on detected drift."""
    detector.add(features)
    status = detector.check()
    if status.get("min_p_value") is not None:
        DRIFT_MIN_P_VALUE.set(status["min_p_value"])
    if status["drift"]:
        DRIFT_TOTAL.inc()
        # Required behaviour: log "Drift detected" (and optional webhook).
        print("Drift detected")
        log_json("drift_detected", drifted_features=status["drifted_features"],
                 min_p_value=status["min_p_value"])
        if DRIFT_WEBHOOK_URL:
            try:
                requests.post(DRIFT_WEBHOOK_URL, json=status, timeout=2)
            except Exception as exc:  # noqa: BLE001 - webhook must never break inference
                log_json("drift_webhook_error", error=str(exc))
    return status


# ---------------------------------------------------------------------------
# API schema
# ---------------------------------------------------------------------------
class PredictRequest(BaseModel):
    # Iris feature vector: [sepal_length, sepal_width, petal_length, petal_width]
    features: List[float]


@app.on_event("startup")
def startup():
    load_artifacts()


@app.get("/health")
def health():
    return {"status": "ok", "model_loaded": model is not None}


@app.get("/metrics")
def metrics():
    return PlainTextResponse(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.post("/predict")
def predict_endpoint(req: PredictRequest):
    start = time.time()
    PREDICTIONS_TOTAL.inc()

    result = predict(req.features)
    drift_status = run_drift_check(req.features)

    latency = time.time() - start
    PREDICTION_LATENCY.observe(latency)

    # Log input + response to stdout (collected by Loki).
    log_json("prediction", input=req.features, output=result,
             drift=drift_status["drift"], latency=latency)

    return {**result, "drift": drift_status["drift"]}
