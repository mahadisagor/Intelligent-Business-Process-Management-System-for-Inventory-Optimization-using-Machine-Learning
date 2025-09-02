"""Flask application exposing inventory forecasting APIs."""

from pathlib import Path
from datetime import datetime
import json
import os

import pandas as pd
from flask import Flask, Response, jsonify, request, render_template

from src import forecast, recommendations, validation

app = Flask(__name__)


# ---------------------------------------------------------------------------
# Data cache and loader
# ---------------------------------------------------------------------------
DATA = {"df": None, "path": None}


def load_transactions():
    """Return cached transactions DataFrame, loading from disk if needed."""

    if DATA["df"] is not None:
        return DATA["df"]

    for p in [
        os.getenv("DATA_PATH", ""),
        "data/transactions_clean_adjusted.csv",
        "6_Data/transactions_clean_adjusted.csv",
    ]:
        if p and os.path.exists(p):
            df = pd.read_csv(p)
            try:
                prod_col = validation.resolve(df, "product_code")
                df[prod_col] = df[prod_col].astype(str)
            except Exception:
                pass
            DATA["df"] = df
            DATA["path"] = p
            app.logger.info(f"Loaded dataset: {p} shape={DATA['df'].shape}")
            return DATA["df"]

    app.logger.warning("No dataset found")
    DATA["df"] = pd.DataFrame()
    DATA["path"] = None
    return DATA["df"]


# Load once at startup – avoid failing if dataset missing
load_transactions()


def _activity_path() -> Path:
    """Return path to the activity log next to the dataset when possible."""
    base = Path(DATA["path"]).parent if DATA.get("path") else Path("data")
    return base / "activity.csv"


# ---------------------------------------------------------------------------
# Frontend routes
# ---------------------------------------------------------------------------


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/upload")
def upload_page():
    """Render the data upload wizard."""
    return render_template("upload.html")


# ---------------------------------------------------------------------------
# Helper endpoints
# ---------------------------------------------------------------------------


@app.get("/api/debug/status")
def api_debug_status():
    """Report dataset path and basic shape information."""
    df = load_transactions()
    cols = list(df.columns) if not df.empty else []
    rows = int(len(df))
    return jsonify({"dataset_path": DATA["path"], "rows": rows, "cols": cols})


@app.get("/health")
def api_health():
    """Simple readiness probe used by the frontend."""
    df = load_transactions()
    return jsonify({"ready": not df.empty})


# ---------------------------------------------------------------------------
# Core API endpoints
# ---------------------------------------------------------------------------


@app.get("/api/products")
def api_products():
    """Return list of available products."""
    df = load_transactions()
    if df.empty:
        return jsonify([])
    try:
        prod = validation.resolve(df, "product_code")
        name = validation.resolve(df, "product_name")
        out = (
            df[[prod, name]]
            .dropna(subset=[prod])
            .drop_duplicates(subset=[prod])
            .rename(columns={prod: "code", name: "name"})
        )
        return jsonify(out.to_dict("records"))
    except Exception:
        return jsonify([])


@app.get("/api/forecast")
def api_forecast():
    """Return forecast series for a given product."""
    df = load_transactions()
    if df.empty:
        return jsonify({
            "series": [],
            "meta": {"error": "No transactions loaded"},
        })

    pid = request.args.get("product")
    try:
        if not pid:
            prod_col = validation.resolve(df, "product_code")
            if df.empty or prod_col not in df:
                return jsonify({"series": [], "meta": {"error": "No products"}})
            pid = df[prod_col].iloc[0]

        method = request.args.get("method", "stats")
        series = forecast.build_series(pid, df=df, method=method)
        payload = {
            "series": [
                {
                    "date": str(d.date() if hasattr(d, "date") else d),
                    "forecast": float(v),
                }
                for d, v in series.items()
            ],
            "meta": {
                "product": str(pid),
                "method": series.attrs.get("method", "unknown"),
                "points": int(len(series)),
            },
        }
        return jsonify(payload)
    except Exception as exc:
        return jsonify({"series": [], "meta": {"error": str(exc)}})


@app.get("/api/recommendations")
def api_recommendations():
    """Return per-product restocking recommendations."""
    df = load_transactions()
    if df.empty:
        return jsonify([])
    try:
        recos = recommendations.build_recommendations(df)
        return jsonify(recos)
    except Exception:
        return jsonify([])


@app.get("/api/inventory")
def api_inventory():
    """Return inventory snapshot for all products."""
    df = load_transactions()
    if df.empty:
        return jsonify([])
    try:
        prod = validation.resolve(df, "product_code")
        ss_col = validation.resolve(df, "safety_stock")
        date_col = validation.resolve(df, "date")
        ss_map = (
            df.sort_values(date_col).groupby(prod)[ss_col].last().to_dict()
        )
        rows = []
        for r in recommendations.build_recommendations(df):
            rows.append(
                {
                    "product": r["code"],
                    "product_name": r["name"],
                    "current_stock": r["current_stock"],
                    "safety_stock": ss_map.get(r["code"], 0),
                    "rop": r["rop"],
                    "recommended": r["recommended"],
                }
            )
        return jsonify(rows)
    except Exception:
        return jsonify([])


@app.get("/api/sales")
def api_sales():
    """Return historical sales series for a product."""
    df = load_transactions()
    if df.empty:
        return jsonify({"dates": [], "values": []})
    pid = request.args.get("product")
    try:
        prod = validation.resolve(df, "product_code")
        dt = validation.resolve(df, "date")
        qty = validation.resolve(df, "qty")
        g = df[df[prod] == str(pid)].copy()
        if g.empty:
            return jsonify({"dates": [], "values": []})
        g[dt] = pd.to_datetime(g[dt], errors="coerce")
        s = g.sort_values(dt).set_index(dt)[qty]
        return jsonify(
            {
                "dates": [d.strftime("%Y-%m-%d") for d in s.index],
                "values": [float(v) for v in s.values],
            }
        )
    except Exception as exc:
        return jsonify({"dates": [], "values": [], "meta": {"error": str(exc)}})


@app.get("/api/alerts")
def api_alerts():
    df = load_transactions()
    if df.empty:
        return jsonify([])
    try:
        rows = []
        for r in recommendations.build_recommendations(df):
            if r["recommended"] > 0:
                rows.append(
                    {
                        "product": r["code"],
                        "product_name": r["name"],
                        "message": f"Order {r['recommended']} units",
                    }
                )
        return jsonify(rows)
    except Exception:
        return jsonify([])


@app.get("/api/transactions")
def api_transactions():
    df = load_transactions()
    if df.empty:
        return jsonify([])
    pid = request.args.get("product")
    limit = int(request.args.get("limit", 5))
    try:
        prod = validation.resolve(df, "product_code")
        dt = validation.resolve(df, "date")
        qty = validation.resolve(df, "qty")
        g = df[df[prod] == str(pid)].copy()
        if g.empty:
            return jsonify([])
        g[dt] = pd.to_datetime(g[dt], errors="coerce")
        g = g.sort_values(dt).tail(limit)
        rows = [
            {
                "ts": d.strftime("%Y-%m-%d"),
                "action": "sale",
                "qty": float(v),
            }
            for d, v in zip(g[dt], g[qty])
        ]
        return jsonify(rows)
    except Exception:
        return jsonify([])


@app.get("/api/product/<pid>/snapshot")
def api_product_snapshot(pid):
    df = load_transactions()
    if df.empty:
        return jsonify(
            {
                "product": pid,
                "product_name": "",
                "current_stock": 0,
                "reorder_point": 0,
                "recommended_order_qty": 0,
                "meta": {"error": "No transactions loaded"},
            }
        )
    try:
        prod = validation.resolve(df, "product_code")
        name = validation.resolve(df, "product_name")
        dt = validation.resolve(df, "date")
        stock = validation.resolve(df, "current_stock")
        ss = validation.resolve(df, "safety_stock")
        lt = validation.resolve(df, "lead_time")
        qty_col = validation.resolve(df, "qty")
        g = df[df[prod] == str(pid)].copy()
        if g.empty:
            return jsonify(
                {
                    "product": pid,
                    "product_name": "",
                    "current_stock": 0,
                    "reorder_point": 0,
                    "recommended_order_qty": 0,
                }
            )
        g[dt] = pd.to_datetime(g[dt], errors="coerce")
        g = g.sort_values(dt)
        latest = g.iloc[-1]
        cs = int(latest.get(stock, 0) or 0)
        ssf = float(latest.get(ss, 0) or 0)
        ltd = int(latest.get(lt, 0) or 0)
        # Aggregate to daily totals to avoid duplicate timestamps, then make daily frequency
        s = g.groupby(g[dt].dt.floor("D"))[qty_col].sum()
        s = s.asfreq("D").fillna(0)
        dpd = float(s.rolling(7, min_periods=1).mean().iloc[-1]) if len(s) else 0.0
        rop = dpd * ltd + ssf
        rec = max(0, int(round(rop - cs)))
        return jsonify(
            {
                "product": str(pid),
                "product_name": str(latest.get(name, "")),
                "current_stock": cs,
                "reorder_point": float(rop),
                "recommended_order_qty": rec,
                "lead_time": ltd,
            }
        )
    except Exception as exc:
        return jsonify(
            {
                "product": str(pid),
                "product_name": "",
                "current_stock": 0,
                "reorder_point": 0,
                "recommended_order_qty": 0,
                "meta": {"error": str(exc)},
            }
        )


@app.post("/api/product/<pid>/lead_time")
def api_set_lead_time(pid):
    """Update the lead time for the latest record of a product and persist."""
    df = load_transactions()
    data = request.get_json(silent=True) or {}
    if df.empty:
        return jsonify({"ok": False, "error": "No data"})
    try:
        new_lt = int(data.get("lead_time", 0))
    except Exception:
        return jsonify({"ok": False, "error": "Invalid lead_time"})
    try:
        prod = validation.resolve(df, "product_code")
        date_col = validation.resolve(df, "date")
        lt_col = validation.resolve(df, "lead_time")
        mask = df[prod] == str(pid)
        if not mask.any():
            return jsonify({"ok": False, "error": "Product not found"})
        g = df.loc[mask, [date_col]].copy()
        g[date_col] = pd.to_datetime(g[date_col], errors="coerce")
        if g[date_col].isna().all():
            idx = df[mask].index[-1]
        else:
            idx = g[date_col].idxmax()
        df.at[idx, lt_col] = new_lt
        DATA["df"] = df
        try:
            if DATA.get("path") and os.path.exists(DATA["path"]):
                df.to_csv(DATA["path"], index=False)
        except Exception:
            pass
        return jsonify({"ok": True})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)})


def _z_from_service_level(sl: float) -> float:
    """Return a Z-score for a given service level (0-1 or 0-100)."""
    # Normalize to 0-1
    try:
        sl = float(sl)
    except Exception:
        sl = 0.95
    if sl > 1:
        sl = sl / 100.0
    table = {
        0.80: 0.84,
        0.85: 1.04,
        0.90: 1.28,
        0.95: 1.65,
        0.975: 1.96,
        0.98: 2.05,
        0.99: 2.33,
        0.995: 2.58,
    }
    nearest = min(table.keys(), key=lambda k: abs(k - sl))
    return table[nearest]


def _calc_safety_stock_core(df: pd.DataFrame, pid: str, window: int, sl: float, sigma_lt: float | None) -> dict:
    prod = validation.resolve(df, "product_code")
    dt = validation.resolve(df, "date")
    qty = validation.resolve(df, "qty")
    lt_col = validation.resolve(df, "lead_time")
    g = df[df[prod] == str(pid)].copy()
    if g.empty:
        return {"safety_stock": 0, "z": 0.0, "mean_daily": 0.0, "sd_daily": 0.0, "lead_time": 0, "sigma_lt": 0.0}
    g[dt] = pd.to_datetime(g[dt], errors="coerce")
    g = g.sort_values(dt)
    s = g.set_index(dt)[qty].asfreq("D").fillna(0)
    if window and window > 0 and len(s) > window:
        s = s.iloc[-window:]
    mean_daily = float(s.mean()) if len(s) else 0.0
    sd_daily = float(s.std(ddof=1)) if len(s) > 1 else 0.0
    lead_time = int(g.iloc[-1].get(lt_col, 0) or 0)
    z = _z_from_service_level(sl)
    sig = float(sigma_lt) if sigma_lt is not None else 0.0
    import math
    if sig > 0:
        ss = z * math.sqrt(max(0.0, lead_time * (sd_daily ** 2) + (mean_daily ** 2) * (sig ** 2)))
    else:
        ss = z * sd_daily * math.sqrt(max(0, lead_time))
    out = max(0, int(round(ss)))
    return {
        "safety_stock": out,
        "z": z,
        "mean_daily": mean_daily,
        "sd_daily": sd_daily,
        "lead_time": lead_time,
        "sigma_lt": sig,
    }


@app.get("/api/product/<pid>/safety_stock/calc")
def api_calc_safety_stock(pid):
    df = load_transactions()
    if df.empty:
        return jsonify({"safety_stock": 0, "meta": {"error": "No data"}})
    try:
        sl_raw = request.args.get("service_level") or request.args.get("sl") or "0.95"
        try:
            sl = float(sl_raw)
        except Exception:
            sl = 0.95
        window = int(request.args.get("window", 56))
        sigma_lt = request.args.get("sigma_lt")
        sig = float(sigma_lt) if sigma_lt not in (None, "", "null", "None") else None
        res = _calc_safety_stock_core(df, pid, window, sl, sig)
        return jsonify({"safety_stock": res["safety_stock"], "details": res})
    except Exception as exc:
        return jsonify({"safety_stock": 0, "meta": {"error": str(exc)}})


@app.post("/api/product/<pid>/safety_stock")
def api_set_safety_stock(pid):
    df = load_transactions()
    if df.empty:
        return jsonify({"ok": False, "error": "No data"})
    data = request.get_json(silent=True) or {}
    try:
        if "safety_stock" in data:
            new_ss = int(data.get("safety_stock", 0))
        else:
            sl = float(data.get("service_level", 0.95))
            window = int(data.get("window", 56))
            sigma_lt = data.get("sigma_lt")
            sig = float(sigma_lt) if sigma_lt not in (None, "", "null", "None") else None
            res = _calc_safety_stock_core(df, pid, window, sl, sig)
            new_ss = int(res["safety_stock"])

        prod = validation.resolve(df, "product_code")
        date_col = validation.resolve(df, "date")
        ss_col = validation.resolve(df, "safety_stock")
        mask = df[prod] == str(pid)
        if not mask.any():
            return jsonify({"ok": False, "error": "Product not found"})
        g = df.loc[mask, [date_col]].copy()
        g[date_col] = pd.to_datetime(g[date_col], errors="coerce")
        idx = g[date_col].idxmax() if not g[date_col].isna().all() else df[mask].index[-1]
        df.at[idx, ss_col] = new_ss
        DATA["df"] = df
        try:
            if DATA.get("path") and os.path.exists(DATA["path"]):
                df.to_csv(DATA["path"], index=False)
        except Exception:
            pass
        return jsonify({"ok": True, "safety_stock": new_ss})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)})


@app.post("/api/action/<action>")
def api_action(action):
    df = load_transactions()
    data = request.get_json(silent=True) or {}
    pid = str(data.get("product", ""))
    qty = int(data.get("qty", 0))
    if df.empty or not pid:
        return jsonify({"ok": False, "error": "No data"})
    try:
        prod = validation.resolve(df, "product_code")
        stock = validation.resolve(df, "current_stock")
        date_col = validation.resolve(df, "date")
        # Find the latest record by date for this product and update that row's stock
        mask = df[prod] == pid
        if not mask.any():
            return jsonify({"ok": False, "error": "Product not found"})
        # Convert to datetime to ensure proper max selection
        g = df.loc[mask, [date_col]].copy()
        g[date_col] = pd.to_datetime(g[date_col], errors="coerce")
        if g[date_col].isna().all():
            # Fallback to last index if dates are invalid
            idx = df[mask].index[-1]
        else:
            idx = g[date_col].idxmax()
        if action == "sell":
            # Decrease stock on the latest record
            df.at[idx, stock] = max(0, df.at[idx, stock] - qty)
            # Append a synthetic sales transaction for today so Sales and Forecast reflect the action
            try:
                qty_col = validation.resolve(df, "qty")
                date_col = validation.resolve(df, "date")
                latest_row = df.loc[idx].copy()
                # Normalize date to YYYY-MM-DD
                today = pd.Timestamp.now().normalize().strftime("%Y-%m-%d")
                latest_row[date_col] = today
                latest_row[qty_col] = int(max(0, qty))
                latest_row[stock] = int(df.at[idx, stock])
                # Append while preserving columns
                df = pd.concat([df, pd.DataFrame([latest_row])], ignore_index=True)
            except Exception:
                # If any issue occurs, we still keep the stock update
                pass
        elif action == "restock":
            df.at[idx, stock] = df.at[idx, stock] + qty
            # Append a synthetic row for today so snapshot/inventory reflect the change consistently
            try:
                qty_col = validation.resolve(df, "qty")
                date_col = validation.resolve(df, "date")
                latest_row = df.loc[idx].copy()
                today = pd.Timestamp.now().normalize().strftime("%Y-%m-%d")
                latest_row[date_col] = today
                # Restock is not a sale; keep qty at 0 to avoid distorting sales series
                latest_row[qty_col] = 0
                latest_row[stock] = int(df.at[idx, stock])
                df = pd.concat([df, pd.DataFrame([latest_row])], ignore_index=True)
            except Exception:
                # Non-fatal: stock update already applied above
                pass
        else:
            return jsonify({"ok": False, "error": "Unknown action"})
        DATA["df"] = df
        # Optionally persist to disk if the dataset was loaded from a known path
        try:
            if DATA.get("path") and os.path.exists(DATA["path"]):
                df.to_csv(DATA["path"], index=False)
        except Exception:
            # Persistence failures should not break the API action
            pass
        # Log activity to sidecar CSV
        try:
            act_path = _activity_path()
            act_path.parent.mkdir(parents=True, exist_ok=True)
            is_new = not act_path.exists() or act_path.stat().st_size == 0
            with act_path.open("a", encoding="utf-8") as fh:
                if is_new:
                    fh.write("ts,product,action,qty\n")
                ts = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                fh.write(f"{ts},{pid},{action},{qty}\n")
        except Exception:
            pass
        return jsonify({"ok": True})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)})


# ---------------------------------------------------------------------------
# Export endpoints
# ---------------------------------------------------------------------------


@app.get("/api/export/inventory.csv")
def export_inventory_csv():
    df = load_transactions()
    if df.empty:
        return Response("", mimetype="text/csv")
    rows = api_inventory().get_json()
    out = pd.DataFrame(rows)
    csv = out.to_csv(index=False)
    return Response(csv, mimetype="text/csv")


@app.get("/api/export/recommendations.csv")
def export_recommendations_csv():
    df = load_transactions()
    if df.empty:
        return Response("", mimetype="text/csv")
    rows = recommendations.build_recommendations(df)
    out = pd.DataFrame(rows)
    csv = out.to_csv(index=False)
    return Response(csv, mimetype="text/csv")


@app.get("/api/activity")
def api_activity():
    """Return recent manual actions (sell/restock) for a product."""
    pid = request.args.get("product")
    limit = int(request.args.get("limit", 5))
    if not pid:
        return jsonify([])
    try:
        path = _activity_path()
        if not path.exists():
            return jsonify([])
        df = pd.read_csv(path)
        cols = {c.lower(): c for c in df.columns}
        for req in ["product", "action", "qty", "ts"]:
            if req not in cols:
                return jsonify([])
        # Normalize types to string for product codes
        df[cols["product"]] = df[cols["product"]].astype(str)
        g = df[df[cols["product"]] == str(pid)].copy()
        if g.empty:
            return jsonify([])
        # Ensure timestamp sorting
        g[cols["ts"]] = pd.to_datetime(g[cols["ts"]], errors="coerce")
        g = g.sort_values(cols["ts"]).tail(limit)
        rows = [
            {"ts": r[cols["ts"]].strftime("%Y-%m-%d %H:%M"), "action": r[cols["action"]], "qty": int(r[cols["qty"]])}
            for _, r in g.iterrows()
        ]
        return jsonify(rows)
    except Exception:
        return jsonify([])


# ---------------------------------------------------------------------------
# Upload / Settings handlers
# ---------------------------------------------------------------------------


@app.post("/api/upload/inspect")
def upload_inspect():
    file = request.files.get("file")
    if not file:
        return jsonify({"ok": False, "error": "No file"})
    try:
        df = pd.read_csv(file)
        cols = list(df.columns)
        suggested = {}
        for key, aliases in validation.ALIASES.items():
            for c in cols:
                if c.lower() in [a.lower() for a in aliases]:
                    suggested[key] = c
                    break
        return jsonify({"ok": True, "columns": cols, "suggested_map": suggested})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)})


@app.post("/api/upload/process")
def upload_process():
    file = request.files.get("file")
    if not file:
        return jsonify({"ok": False, "error": "No file"})
    mapping_raw = request.form.get("mapping")
    try:
        df = pd.read_csv(file)
        if mapping_raw:
            mapping = json.loads(mapping_raw)
            df = df.rename(columns=mapping)
        out_path = Path("data/transactions_clean_adjusted.csv")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(out_path, index=False)
        DATA["df"] = None
        load_transactions()

        prod_col = validation.resolve(df, "product_code")
        products = (
            df[prod_col].dropna().astype(str).unique().tolist()
            if prod_col in df
            else []
        )
        rows = int(len(df))
        return jsonify({"ok": True, "products": products, "rows": rows})
    except Exception as exc:
        return jsonify({"ok": False, "error": str(exc)})

if __name__ == "__main__":
    app.run(debug=True)
