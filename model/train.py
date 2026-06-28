"""Training / retraining script for the aiops-quality-project inference service.

Trains a RandomForest classifier on the Iris dataset and saves two artifacts
that the FastAPI service loads at startup:

  * ``model.pkl``      — the serialized scikit-learn pipeline used for inference.
  * ``reference.json`` — a sample of the training feature distribution, used by
                         the drift detector (Kolmogorov–Smirnov test) as the
                         "reference" data to compare live traffic against.

The script is intentionally self-contained so it can run as a CI "retrain" job
(see .gitlab-ci.yml) without any external services.

Author: beztapok
"""

import json
import os

import joblib
import numpy as np
from sklearn.datasets import load_iris
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

# Where to write artifacts. Overridable so CI can redirect output.
OUTPUT_DIR = os.environ.get("MODEL_OUTPUT_DIR", os.path.dirname(os.path.abspath(__file__)))
MODEL_PATH = os.path.join(OUTPUT_DIR, "model.pkl")
REFERENCE_PATH = os.path.join(OUTPUT_DIR, "reference.json")

# Allow CI to bump these via env so each retrain is reproducible yet traceable.
RANDOM_STATE = int(os.environ.get("TRAIN_RANDOM_STATE", "42"))
N_ESTIMATORS = int(os.environ.get("TRAIN_N_ESTIMATORS", "200"))


def train():
    print("Loading Iris dataset...")
    data = load_iris()
    X, y = data.data, data.target
    feature_names = list(data.feature_names)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=RANDOM_STATE, stratify=y
    )

    print(f"Training RandomForest (n_estimators={N_ESTIMATORS}, random_state={RANDOM_STATE})...")
    model = Pipeline(
        steps=[
            ("scaler", StandardScaler()),
            ("clf", RandomForestClassifier(n_estimators=N_ESTIMATORS, random_state=RANDOM_STATE)),
        ]
    )
    model.fit(X_train, y_train)

    accuracy = float(model.score(X_test, y_test))
    print(f"Validation accuracy: {accuracy:.4f}")

    # Persist the model.
    joblib.dump(model, MODEL_PATH)
    print(f"Saved model -> {MODEL_PATH}")

    # Persist the reference distribution for drift detection.
    reference = {
        "feature_names": feature_names,
        "target_names": list(data.target_names),
        "accuracy": accuracy,
        "n_estimators": N_ESTIMATORS,
        "random_state": RANDOM_STATE,
        # Per-feature reference samples (training set) for the KS drift test.
        "features": np.asarray(X_train, dtype=float).T.tolist(),
    }
    with open(REFERENCE_PATH, "w") as f:
        json.dump(reference, f)
    print(f"Saved drift reference -> {REFERENCE_PATH}")

    return accuracy


if __name__ == "__main__":
    train()
