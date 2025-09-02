ALIASES = {
    "product_code": ["product_code", "product", "sku", "code", "item_code"],
    "product_name": ["product_name", "name", "item_name"],
    "date": ["date", "transaction_date", "day", "ds"],
    "qty": ["sales_quantity", "quantity", "qty", "units"],
    "current_stock": ["current_stock", "stock", "on_hand"],
    "safety_stock": ["safety_stock", "ss"],
    "lead_time": ["supplier_lead_time_days", "lead_time", "lt_days"],
}


def resolve(df, key):
    """Return the first column in ``df`` matching ``key`` aliases."""
    for name in ALIASES.get(key, []):
        if name in df.columns:
            return name
    raise KeyError(f"Missing column for {key}; have: {list(df.columns)}")
