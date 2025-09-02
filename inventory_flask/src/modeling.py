from __future__ import annotations
"""Lightweight modeling utilities for forecasting uploaded sales data."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import json
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor

try:  # optional dependency
    from xgboost import XGBRegressor  # type: ignore
    XGB_OK = True
except Exception:  # pragma: no cover - xgboost is optional
    XGB_OK = False


@dataclass
class ModelArtifacts:
    """Paths and metadata for a trained model."""
    algo: str
    feature_cols: List[str]
    date_col: str
    code_col: str
    target_col: str
    horizon: int
    model_path: Path
    meta_path: Path


# ---------------------------------------------------------------------------
# Basic helpers

def normalize_codes(df: pd.DataFrame, code_col: str) -> pd.Series:
    """Return normalised product codes as strings with trailing .0 removed."""
    s = df[code_col].astype(str).str.strip()
    return s.str.replace(r"\.0$", "", regex=True)


def ensure_daily(df: pd.DataFrame, date_col: str, key_cols: List[str]) -> pd.DataFrame:
    """Ensure the dataframe has daily rows for each key combination."""
    df = df.copy()
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    groups: List[pd.DataFrame] = []
    for keys, grp in df.groupby(key_cols):
        idx = pd.date_range(grp[date_col].min(), grp[date_col].max(), freq="D")
        filled = grp.set_index(date_col).reindex(idx)
        for col in grp.columns:
            if col in key_cols:
                continue
            if pd.api.types.is_numeric_dtype(grp[col]):
                filled[col] = filled[col].fillna(0)
            else:
                filled[col] = filled[col].fillna(method="ffill").fillna(method="bfill")
        filled = filled.reset_index().rename(columns={"index": date_col})
        if not isinstance(keys, tuple):
            keys = (keys,)
        for i, k in enumerate(key_cols):
            filled[k] = filled[k].fillna(keys[i])
        groups.append(filled)
    return pd.concat(groups, ignore_index=True)


# ---------------------------------------------------------------------------
# Feature engineering

def build_features(
    df: pd.DataFrame,
    date_col: str,
    code_col: str,
    target_col: str,
    extra: Dict[str, str] | None = None,
) -> Tuple[pd.DataFrame, List[str]]:
    """Create calendar, lag and rolling features for modeling."""
    extra = extra or {}
    df = df.copy()
    df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
    df.sort_values([code_col, date_col], inplace=True)

    df["dow"] = df[date_col].dt.dayofweek
    df["dom"] = df[date_col].dt.day
    df["month"] = df[date_col].dt.month
    df["is_weekend"] = (df["dow"] >= 5).astype(int)

    grp = df.groupby(code_col)
    for lag in [1, 7, 14, 28]:
        df[f"lag_{lag}"] = grp[target_col].shift(lag)
    for win in [7, 14]:
        df[f"roll_{win}"] = grp[target_col].rolling(win).mean().reset_index(level=0, drop=True)

    feature_cols = [
        "dow",
        "dom",
        "month",
        "is_weekend",
        *[f"lag_{l}" for l in [1, 7, 14, 28]],
        *[f"roll_{w}" for w in [7, 14]],
    ]

    promo_col = extra.get("promo_flag", "promo_flag")
    if promo_col in df.columns:
        df[promo_col] = pd.to_numeric(df[promo_col], errors="coerce").fillna(0)
        df.rename(columns={promo_col: "promo_flag"}, inplace=True)
        feature_cols.append("promo_flag")

    df.dropna(subset=[target_col], inplace=True)
    df[feature_cols] = df[feature_cols].fillna(0)
    return df[[date_col, code_col, target_col] + feature_cols], feature_cols


# ---------------------------------------------------------------------------
# Model training / persistence

def train_model(
    df_feats: pd.DataFrame,
    feature_cols: List[str],
    target_col: str,
    algo: str = "rf",
) -> Tuple[object, Dict[str, float]]:
    """Train a simple regression model and return metrics."""
    df_feats = df_feats.sort_values(df_feats.columns[0])
    split = int(len(df_feats) * 0.8)
    train, valid = df_feats.iloc[:split], df_feats.iloc[split:]
    X_train, y_train = train[feature_cols], train[target_col]
    X_valid, y_valid = valid[feature_cols], valid[target_col]

    if algo == "xgb" and XGB_OK:
        model = XGBRegressor(
            n_estimators=200,
            learning_rate=0.1,
            max_depth=6,
            subsample=0.8,
            colsample_bytree=0.8,
            random_state=42,
        )
    else:
        algo = "rf"
        model = RandomForestRegressor(n_estimators=200, random_state=42)

    model.fit(X_train, y_train)
    pred = model.predict(X_valid)
    mae = float(np.mean(np.abs(pred - y_valid)))
    rmse = float(np.sqrt(np.mean((pred - y_valid) ** 2)))
    mape = float(np.mean(np.abs((pred - y_valid) / np.maximum(y_valid, 1e-8))) * 100)
    metrics = {"mae": mae, "rmse": rmse, "mape": mape}
    return model, metrics


def save_model(
    model: object,
    artifacts_dir: Path,
    algo: str,
    feature_cols: List[str],
    date_col: str,
    code_col: str,
    target_col: str,
    horizon: int,
    metrics: Dict[str, float] | None = None,
) -> ModelArtifacts:
    """Persist model and metadata to disk."""
    artifacts_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.utcnow().strftime("%Y%m%d%H%M%S")
    model_path = artifacts_dir / f"{algo}_{ts}.pkl"
    joblib.dump(model, model_path)
    meta = {
        "algo": algo,
        "feature_cols": feature_cols,
        "date_col": date_col,
        "code_col": code_col,
        "target_col": target_col,
        "horizon": horizon,
        "model_path": model_path.name,
    }
    if metrics:
        meta["metrics"] = metrics
    meta_path = artifacts_dir / "model_metadata.json"
    meta_path.write_text(json.dumps(meta, indent=2))
    return ModelArtifacts(algo, feature_cols, date_col, code_col, target_col, horizon, model_path, meta_path)


def load_model(artifacts_dir: Path) -> Optional[Tuple[object, Dict]]:
    """Load model and metadata if present."""
    meta_path = artifacts_dir / "model_metadata.json"
    if not meta_path.exists():
        return None
    try:
        meta = json.loads(meta_path.read_text())
        model_file = artifacts_dir / meta.get("model_path", "")
        if not model_file.exists():
            return None
        model = joblib.load(model_file)
        return model, meta
    except Exception:
        return None


# ---------------------------------------------------------------------------
# Forecasting

def forecast_horizon(
    model: object,
    df_history: pd.DataFrame,
    feature_cols: List[str],
    date_col: str,
    code_col: str,
    horizon: int,
) -> pd.DataFrame:
    """Recursive multi-step forecasting using a fitted model."""
    df_history = df_history.copy()
    df_history[date_col] = pd.to_datetime(df_history[date_col], errors="coerce")
    target_col = "sales_quantity"
    results: List[Dict] = []
    for code, grp in df_history.groupby(code_col):
        grp = grp.sort_values(date_col).reset_index(drop=True)
        last_date = grp[date_col].max()
        hist = grp[[date_col, target_col]].copy()
        for step in range(1, horizon + 1):
            next_date = last_date + pd.Timedelta(days=step)
            row = {
                "dow": next_date.dayofweek,
                "dom": next_date.day,
                "month": next_date.month,
                "is_weekend": int(next_date.dayofweek >= 5),
            }
            for lag in [1, 7, 14, 28]:
                row[f"lag_{lag}"] = hist[target_col].iloc[-lag] if len(hist) >= lag else hist[target_col].iloc[-1]
            for win in [7, 14]:
                row[f"roll_{win}"] = hist[target_col].tail(win).mean()
            if "promo_flag" in feature_cols:
                row["promo_flag"] = 0
            X = pd.DataFrame([row])[feature_cols]
            pred = float(model.predict(X)[0])
            pred = max(pred, 0.0)
            results.append({date_col: next_date, code_col: code, "forecast": pred})
            hist = pd.concat([hist, pd.DataFrame({date_col: [next_date], target_col: [pred]})], ignore_index=True)
    return pd.DataFrame(results)


def baseline_forecast(
    df_history: pd.DataFrame,
    date_col: str,
    code_col: str,
    target_col: str,
    horizon: int,
) -> pd.DataFrame:
    """Simple moving average baseline forecast."""
    df_history = df_history.copy()
    df_history[date_col] = pd.to_datetime(df_history[date_col], errors="coerce")
    rows: List[Dict] = []
    for code, grp in df_history.groupby(code_col):
        grp = grp.sort_values(date_col)
        window = grp[target_col].tail(28)
        mean = max(window.mean(), 0.0)
        last_date = grp[date_col].max()
        for i in range(1, horizon + 1):
            rows.append({
                date_col: last_date + pd.Timedelta(days=i),
                code_col: code,
                "forecast": float(mean),
            })
    return pd.DataFrame(rows)


__all__ = [
    "ModelArtifacts",
    "normalize_codes",
    "ensure_daily",
    "build_features",
    "train_model",
    "save_model",
    "load_model",
    "forecast_horizon",
    "baseline_forecast",
    "XGB_OK",
]
