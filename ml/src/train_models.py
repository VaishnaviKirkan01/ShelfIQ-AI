"""Train ShelfIQ demand-forecast and stockout-risk models from the cleaned dataset.
Run from the repository root: python ml/src/train_models.py
"""
from __future__ import annotations

import json
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.metrics import (accuracy_score, average_precision_score, f1_score,
                             mean_absolute_error, mean_squared_error, precision_score,
                             r2_score, recall_score, roc_auc_score)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "backend" / "datasets" / "processed" / "perishable_inventory_clean.csv"
ARTIFACTS = ROOT / "ml" / "artifacts"
ARTIFACTS.mkdir(parents=True, exist_ok=True)


def pipeline(model, numeric, categorical):
    prep = ColumnTransformer([
        ("numeric", "passthrough", numeric),
        ("category", OneHotEncoder(handle_unknown="ignore"), categorical),
    ])
    return Pipeline([("preprocess", prep), ("model", model)])


def main():
    df = pd.read_csv(DATA)
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["stockout_flag", "units_sold", "category"])

    numeric = ["product_id", "opening_stock", "units_received", "unit_price",
               "discount_pct", "days_to_expiry", "temperature_c"]
    categorical = ["category"]
    X = df[numeric + categorical].copy()
    y_stockout = df["stockout_flag"].astype(int)

    X_train, X_test, y_train, y_test = train_test_split(
        X, y_stockout, test_size=0.2, random_state=42, stratify=y_stockout
    )
    classifier = pipeline(RandomForestClassifier(
        n_estimators=300, min_samples_leaf=2, class_weight="balanced_subsample",
        random_state=42, n_jobs=-1
    ), numeric, categorical)
    classifier.fit(X_train, y_train)
    predicted = classifier.predict(X_test)
    probability = classifier.predict_proba(X_test)[:, 1]
    classifier_metrics = {
        "accuracy": round(float(accuracy_score(y_test, predicted)), 4),
        "precision": round(float(precision_score(y_test, predicted, zero_division=0)), 4),
        "recall": round(float(recall_score(y_test, predicted, zero_division=0)), 4),
        "f1": round(float(f1_score(y_test, predicted, zero_division=0)), 4),
        "roc_auc": round(float(roc_auc_score(y_test, probability)), 4),
        "average_precision": round(float(average_precision_score(y_test, probability)), 4),
        "test_rows": int(len(y_test)),
        "positive_test_rows": int(y_test.sum()),
    }
    joblib.dump({"pipeline": classifier, "features": numeric + categorical,
                 "target": "stockout_flag", "model_name": "Random Forest Stockout Classifier"},
                ARTIFACTS / "stockout_classifier.joblib")

    demand_features = numeric + categorical
    Xd = df[demand_features].copy()
    yd = df["units_sold"].astype(float)
    X_train, X_test, y_train, y_test = train_test_split(
        Xd, yd, test_size=0.2, random_state=42
    )
    regressor = pipeline(RandomForestRegressor(
        n_estimators=300, min_samples_leaf=2, random_state=42, n_jobs=-1
    ), numeric, categorical)
    regressor.fit(X_train, y_train)
    demand_pred = np.maximum(regressor.predict(X_test), 0)
    demand_metrics = {
        "mae": round(float(mean_absolute_error(y_test, demand_pred)), 3),
        "rmse": round(float(np.sqrt(mean_squared_error(y_test, demand_pred))), 3),
        "r2": round(float(r2_score(y_test, demand_pred)), 4),
        "test_rows": int(len(y_test)),
    }
    joblib.dump({"pipeline": regressor, "features": demand_features,
                 "target": "units_sold", "model_name": "Random Forest Demand Regressor"},
                ARTIFACTS / "demand_forecast.joblib")

    report = {
        "dataset": "backend/datasets/processed/perishable_inventory_clean.csv",
        "dataset_rows": int(len(df)), "train_test_split": "80/20",
        "random_state": 42, "models": {
            "stockout_classifier": {"name": "Random Forest", "metrics": classifier_metrics},
            "demand_forecast": {"name": "Random Forest Regressor", "metrics": demand_metrics},
        },
        "limitations": "Metrics are from a random holdout split of the supplied cleaned dataset. They are not live production monitoring metrics."
    }
    (ARTIFACTS / "metrics.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
