
# Inventory Optimisation — Flask UI

This is a minimal Flask integration that plugs into your forecasting + inventory logic.

## Run locally

```bash
python -m venv .venv
. .venv/Scripts/activate      # on Windows
pip install -r requirements.txt
python app.py
```

Open http://localhost:5000

## Bring your own data

Place CSVs in `data/` with the following minimal schemas:

- `forecasts.csv` — columns: `date,product,forecast` (date parseable)
- `inventory.csv` — columns: `product,current_stock,safety_stock`
- (optional) `settings.json` — e.g. `{"default_lead_time": 4}`

The app will compute ROP = (Daily Forecast × Lead Time) + Safety Stock, show alerts,
and let you export a report CSV.

## Hook points

Replace `latest_daily_forecast` and `build_alerts` with calls into your
existing Python notebook functions or saved models.


## Direct integration with your notebook outputs

Edit `data/config.json` and set:
```json
{
  "forecasts_path": "I:/.../your_forecasts.parquet",
  "inventory_path": "I:/.../your_inventory.csv",
  "date_col": "date",
  "product_col": "product",
  "forecast_col": "yhat",
  "current_stock_col": "on_hand",
  "safety_stock_col": "safety_stock",
  "default_lead_time": 4
}
```
- Parquet, CSV, and Excel are supported.
- Column names are auto-detected if you leave any empty (e.g., `yhat`, `pred`, `sku`, `on_hand`).  
- If `safety_stock` is missing, the app estimates it as 20% of the recent mean forecast per product.

Export from your notebook like:
```python
forecast_df.to_parquet(".../your_forecasts.parquet", index=False)  # or to_csv(...)
inventory_df.to_csv(".../your_inventory.csv", index=False)
```

## Uploading data through the UI

The **Upload** page accepts either a single CSV named `transactions_daily.csv` or a ZIP
containing `sales.csv` (and optional inventory/catalog files). Required columns are
`date`, `product_id`, and `sales_quantity`. The wizard lets a user map custom column
names and choose between a quick mean-based forecast or a full in-app training run.
Processed artifacts are written under `inventory_flask/data/` as `forecasts.csv`,
`inventory.csv`, and an updated `config.json`.
