"""Train the nutrient prediction model.

The model reads a food's name (for example "Amul toned milk, 200 ml") and
predicts six nutrients for one serving: calories, protein, fat, carbs,
sodium and sugar.

Data: the MyFitnessPal food-diary dataset. The raw dump has 587,186 diary
rows; data/mfp_foods_cleaned.csv is the cleaned food-level export from it.

Usage:
    python ml/train.py --data data/mfp_foods_cleaned.csv
"""

import argparse
import json
import re
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import TransformedTargetRegressor
from sklearn.dummy import DummyRegressor
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import train_test_split
from sklearn.pipeline import FeatureUnion, Pipeline

TARGETS = ["Calories", "Protein", "Fat", "Carbs", "Sodium", "Sugar"]

# Values above these are almost always typing mistakes in the diaries
# (for example 99,999 calories for a cup of tea), so those rows are dropped.
UPPER_LIMITS = {
    "Calories": 2500,
    "Protein": 200,
    "Fat": 200,
    "Carbs": 400,
    "Sodium": 6000,
    "Sugar": 250,
}

ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"


def normalize_name(name: str) -> str:
    """Lower-case a food name and squeeze extra spaces."""
    name = str(name).lower()
    name = re.sub(r"\s+", " ", name)
    return name.strip()


def load_and_clean(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, usecols=["food_name", *TARGETS])
    rows_raw = len(df)

    df = df.dropna(subset=["food_name", *TARGETS])
    for col, limit in UPPER_LIMITS.items():
        df = df[(df[col] >= 0) & (df[col] <= limit)]
    df = df[df["Calories"] > 0]

    # Energy check (Atwater factors): carbs and protein give about 4 kcal per
    # gram and fat about 9. If the logged calories are far from that sum, the
    # row was typed wrong or the columns are mixed up, so it is dropped.
    expected = 4 * df["Carbs"] + 4 * df["Protein"] + 9 * df["Fat"]
    tolerance = np.maximum(30, 0.25 * df["Calories"])
    df = df[(df["Calories"] - expected).abs() <= tolerance]

    # The same food is logged many times by different people. Collapse each
    # food to one row (median values) so the same food can never be in both
    # the training set and the test set.
    df["food_name"] = df["food_name"].map(normalize_name)
    foods = df.groupby("food_name", as_index=False)[TARGETS].median()

    print(f"rows in file:        {rows_raw:,}")
    print(f"rows after cleaning: {len(df):,}")
    print(f"unique foods:        {len(foods):,}")
    return foods


def build_model() -> TransformedTargetRegressor:
    features = FeatureUnion(
        [
            # whole words and word pairs: "chicken breast", "brown rice"
            ("words", TfidfVectorizer(ngram_range=(1, 2), min_df=2, max_features=60000, sublinear_tf=True)),
            # character pieces: catch spelling variants and units like "100 g"
            ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=3, max_features=80000, sublinear_tf=True)),
        ]
    )
    pipeline = Pipeline([("features", features), ("ridge", Ridge(alpha=1.0))])
    # Nutrient values are very skewed (most foods are small, a few are huge),
    # so the model learns log(1 + value) and we convert back afterwards.
    return TransformedTargetRegressor(regressor=pipeline, func=np.log1p, inverse_func=np.expm1)


def evaluate(y_true: pd.DataFrame, y_pred: np.ndarray) -> dict:
    report = {}
    for i, col in enumerate(TARGETS):
        report[col] = {
            "mae": round(float(mean_absolute_error(y_true[col], y_pred[:, i])), 2),
            "r2": round(float(r2_score(y_true[col], y_pred[:, i])), 3),
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", default="data/mfp_foods_cleaned.csv")
    args = parser.parse_args()

    foods = load_and_clean(Path(args.data))
    X = foods["food_name"]
    y = foods[TARGETS]
    X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2, random_state=42)

    baseline = DummyRegressor(strategy="median").fit(X_train.to_frame(), y_train)
    baseline_scores = evaluate(y_test, baseline.predict(X_test.to_frame()))

    model = build_model()
    model.fit(X_train, y_train)
    predictions = np.clip(model.predict(X_test), 0, None)
    scores = evaluate(y_test, predictions)

    print(f"\n{'nutrient':<10}{'MAE':>10}{'R2':>8}   baseline MAE")
    for col in TARGETS:
        print(f"{col:<10}{scores[col]['mae']:>10}{scores[col]['r2']:>8}   {baseline_scores[col]['mae']}")

    # Refit on every food before saving, so the app gets the most data.
    model.fit(X, y)
    ARTIFACT_DIR.mkdir(exist_ok=True)
    joblib.dump(model, ARTIFACT_DIR / "nutrient_model.joblib", compress=3)

    metrics = {
        "train_foods": int(len(X_train)),
        "test_foods": int(len(X_test)),
        "targets": TARGETS,
        "test_scores": scores,
        "baseline_median_scores": baseline_scores,
    }
    (ARTIFACT_DIR / "metrics.json").write_text(json.dumps(metrics, indent=2))
    print(f"\nsaved model and metrics to {ARTIFACT_DIR}")


if __name__ == "__main__":
    main()
