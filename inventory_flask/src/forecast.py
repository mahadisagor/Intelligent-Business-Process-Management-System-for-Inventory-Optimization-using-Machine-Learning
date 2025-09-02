import pandas as pd
import numpy as np
from statsmodels.tsa.holtwinters import ExponentialSmoothing

from . import validation, model_loader


def build_features(s: pd.Series) -> pd.DataFrame:
    df = pd.DataFrame({"y": s})
    df["lag_1"] = df["y"].shift(1).fillna(0)
    df["lag_7"] = df["y"].shift(7).fillna(0)
    df["rolling_7"] = df["y"].rolling(7, min_periods=1).mean()
    df["dayofweek"] = df.index.dayofweek
    df["month"] = df.index.month
    return df.fillna(0)


def ml_forecast(df: pd.DataFrame, product_code: str, horizon: int = 30, prefer: str = "xgb") -> pd.Series:
    rf, xgb = model_loader.get_models()
    prod_col = validation.resolve(df, "product_code")
    date_col = validation.resolve(df, "date")
    qty_col = validation.resolve(df, "qty")
    g = df[df[prod_col] == str(product_code)].copy()
    if g.empty:
        return pd.Series([], dtype=float)
    g[date_col] = pd.to_datetime(g[date_col], errors="coerce")
    s = g.set_index(date_col)[qty_col].asfreq("D").fillna(0)
    model = xgb if (prefer == "xgb" and xgb is not None) else (rf if rf is not None else None)
    if model is None:
        return pd.Series([], dtype=float)
    out, hist = [], s.copy()
    for _ in range(horizon):
        feats = build_features(hist).iloc[-1:].drop(columns=["y"])
        yhat = float(model.predict(feats)[0])
        next_date = hist.index[-1] + pd.Timedelta(days=1)
        out.append((next_date, yhat))
        hist.loc[next_date] = yhat
    return pd.Series(dict(out))


def build_series(
    product_code: str,
    df: pd.DataFrame | None = None,
    method: str = "stats",
    horizon: int = 30,
) -> pd.Series:
    """Return forecast series for ``product_code``.

    ``method`` of ``ml`` attempts to use joblib models (RF/XGB) if available and
    falls back to statistical approaches otherwise. Statistical forecasts use
    Holt-Winters when there are at least 14 observations; otherwise the trailing
    7-day rolling mean of recent history is returned. Any error results in an
    empty ``pd.Series``.
    """

    try:
        if df is None:
            return pd.Series([], dtype=float)

        prod = validation.resolve(df, "product_code")
        dt = validation.resolve(df, "date")
        qty = validation.resolve(df, "qty")

        g = df[df[prod] == str(product_code)].copy()
        if g.empty:
            return pd.Series([], dtype=float)

        g[dt] = pd.to_datetime(g[dt], errors="coerce")
        # Aggregate to daily totals to avoid duplicate timestamps, then ensure daily frequency
        s = g.groupby(g[dt].dt.floor("D"))[qty].sum()
        s = s.asfreq("D").fillna(0)

        if method == "ml":
            m = ml_forecast(df, product_code, horizon=horizon)
            if len(m):
                m.attrs["method"] = "ml"
                return m

        if len(s) >= 14:
            model = ExponentialSmoothing(s, seasonal="add", seasonal_periods=7).fit()
            f = model.forecast(horizon)
            f.attrs["method"] = "holt_winters"
            return f

        r = s.rolling(7, min_periods=1).mean().iloc[-horizon:]
        r.attrs["method"] = "rolling"
        return r
    except Exception:
        return pd.Series([], dtype=float)
