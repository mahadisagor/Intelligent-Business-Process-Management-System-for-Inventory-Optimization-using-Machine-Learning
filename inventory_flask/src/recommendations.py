import pandas as pd
from . import validation


def build_recommendations(df):
    prod = validation.resolve(df, "product_code")
    name = validation.resolve(df, "product_name")
    dt = validation.resolve(df, "date")
    stock = validation.resolve(df, "current_stock")
    ss = validation.resolve(df, "safety_stock")
    lt = validation.resolve(df, "lead_time")
    qty = validation.resolve(df, "qty")
    rows = []
    for code, g in df.groupby(prod):
        # Ensure datetime for accurate daily aggregation
        g = g.copy()
        g[dt] = pd.to_datetime(g[dt], errors="coerce")
        g = g.sort_values(dt)
        latest = g.iloc[-1]
        cs = int(latest.get(stock, 0) or 0)
        ssf = float(latest.get(ss, 0) or 0)
        ltd = int(latest.get(lt, 0) or 0)
        # Aggregate to daily totals first to handle duplicate timestamps (e.g., multiple actions same day)
        s = g.groupby(g[dt].dt.floor("D"))[qty].sum()
        s = s.asfreq("D").fillna(0)
        dpd = float(s.rolling(7, min_periods=1).mean().iloc[-1]) if len(s) else 0.0
        rop = dpd * ltd + ssf
        rec = max(0, int(round(rop - cs)))
        rows.append(
            {
                "code": str(code),
                "name": str(latest.get(name, "")),
                "current_stock": cs,
                "rop": float(rop),
                "recommended": rec,
                "at_risk": cs < rop,
            }
        )
    return rows
