"""Loads the trained scikit-learn model once and serves predictions.

The model was trained by ml/train.py. It takes a food name and returns the
six nutrients for one serving.
"""

from functools import lru_cache

import joblib
import numpy as np
from django.conf import settings

# Order of the model's outputs (same as TARGETS in ml/train.py).
MODEL_OUTPUTS = ["calories", "protein", "fat", "carbs", "sodium", "sugar"]


@lru_cache(maxsize=1)
def get_model():
    """Load the model from disk the first time it is needed, then keep it."""
    return joblib.load(settings.NUTRIENT_MODEL_PATH)


def predict_nutrients(names: list[str]) -> list[dict]:
    model = get_model()
    cleaned = [" ".join(str(n).lower().split()) for n in names]
    raw = np.clip(model.predict(cleaned), 0, None)
    return [{field: round(float(value), 1) for field, value in zip(MODEL_OUTPUTS, row)} for row in raw]
