import pandas as pd
import sys, pathlib
sys.path.append(str(pathlib.Path(__file__).resolve().parents[1] / 'inventory_flask'))
from src import recommendations, validation
import app as app_mod

CANON = validation.CANON


def make_df(rows):
    return pd.DataFrame(rows)


def test_at_risk_cases():
    df = make_df([
        {CANON["date"]: "2025-05-01", CANON["product"]: "A", CANON["quantity"]: 5,
         CANON["current_stock"]: 0, CANON["safety_stock"]: 0, CANON["lead_time"]: 1,
         CANON["name"]: "Alpha"},
        {CANON["date"]: "2025-05-02", CANON["product"]: "B", CANON["quantity"]: 1,
         CANON["current_stock"]: 10, CANON["safety_stock"]: 0, CANON["lead_time"]: 1,
         CANON["name"]: "Beta"},
    ])
    recs = recommendations.compute_recommendations(df)
    by_code = {r["code"]: r for r in recs}
    assert by_code["A"]["at_risk"] is True
    assert by_code["B"]["at_risk"] is False


def test_dedup_latest_stock():
    df = make_df([
        {CANON["date"]: "2025-05-01", CANON["product"]: "A", CANON["quantity"]: 1,
         CANON["current_stock"]: 5, CANON["safety_stock"]: 0, CANON["lead_time"]: 1},
        {CANON["date"]: "2025-05-02", CANON["product"]: "A", CANON["quantity"]: 1,
         CANON["current_stock"]: 9, CANON["safety_stock"]: 0, CANON["lead_time"]: 1},
    ])
    rec = recommendations.compute_recommendations(df)[0]
    assert rec["current_stock"] == 9


def test_forecast_endpoint_returns_series(monkeypatch):
    df = make_df([
        {CANON["date"]: "2025-05-01", CANON["product"]: "A", CANON["quantity"]: 1},
        {CANON["date"]: "2025-05-02", CANON["product"]: "A", CANON["quantity"]: 2},
    ])
    monkeypatch.setattr(app_mod, "_read_sales_history", lambda: df)
    monkeypatch.setattr(app_mod, "data_ready", lambda: True)
    with app_mod.app.test_client() as client:
        resp = client.get("/api/forecast?product=A")
        assert resp.status_code == 200
        data = resp.get_json()
        assert isinstance(data, list)
        assert len(data) > 1
