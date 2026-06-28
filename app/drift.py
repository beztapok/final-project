"""Data-drift detector based on the two-sample Kolmogorov–Smirnov test.

The detector keeps a sliding window of the most recent feature vectors seen by
the service. Once the window is full it compares, feature by feature, the live
distribution against the reference distribution captured at training time
(``reference.json``). If for any feature the KS p-value drops below the
threshold (i.e. the live data no longer looks like the training data), drift is
flagged.

This is a lightweight, dependency-light alternative to Alibi Detect / Great
Expectations and is fully testable locally.

Author: beztapok
"""

from collections import deque
from typing import List, Optional

import numpy as np
from scipy.stats import ks_2samp


class DriftDetector:
    def __init__(
        self,
        reference_features: List[List[float]],
        feature_names: Optional[List[str]] = None,
        window_size: int = 50,
        p_value_threshold: float = 0.05,
    ):
        # reference_features: list (per feature) of reference samples.
        self.reference = [np.asarray(col, dtype=float) for col in reference_features]
        self.n_features = len(self.reference)
        self.feature_names = feature_names or [f"f{i}" for i in range(self.n_features)]
        self.window_size = window_size
        self.p_value_threshold = p_value_threshold
        self._window: deque = deque(maxlen=window_size)

    def add(self, features: List[float]) -> None:
        """Record one live observation into the sliding window."""
        self._window.append(list(features))

    def ready(self) -> bool:
        return len(self._window) >= self.window_size

    def check(self) -> dict:
        """Run the KS test per feature against the reference distribution.

        Returns a dict with ``drift`` (bool), the minimum p-value across
        features and the list of drifted feature names.
        """
        if not self.ready():
            return {"drift": False, "ready": False, "min_p_value": None, "drifted_features": []}

        window = np.asarray(self._window, dtype=float)
        drifted = []
        min_p = 1.0
        for i in range(self.n_features):
            stat, p_value = ks_2samp(self.reference[i], window[:, i])
            min_p = min(min_p, float(p_value))
            if p_value < self.p_value_threshold:
                drifted.append(self.feature_names[i])

        return {
            "drift": len(drifted) > 0,
            "ready": True,
            "min_p_value": min_p,
            "drifted_features": drifted,
        }
