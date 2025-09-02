from __future__ import annotations

import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path


def generate_sample_data(data_dir: Path, rows: int = 1000, products: int = 12, days: int = 120) -> None:
    """Generate sample transactions and inventory seed files."""
    data_dir = Path(data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)

    start = date.today() - timedelta(days=days - 1)
    product_ids = [f"P{idx:03d}" for idx in range(1, products + 1)]

    tx_path = data_dir / "transactions.csv"
    with tx_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["date", "product_id", "sales_quantity", "store_id", "price", "promo_flag"])
        count = 0
        d = start
        while count < rows:
            for pid in product_ids:
                dow = d.weekday()
                base = 20 + 10 * math.sin(2 * math.pi * dow / 7)
                noise = random.gauss(0, 3)
                qty = max(0, round(base + noise))
                writer.writerow([
                    d.strftime("%Y-%m-%d"),
                    pid,
                    qty,
                    random.randint(1, 3),
                    round(random.uniform(5, 20), 2),
                    1 if random.random() < 0.1 else 0,
                ])
                count += 1
                if count >= rows:
                    break
            d += timedelta(days=1)

    inv_path = data_dir / "current_stock_seed.csv"
    with inv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["product_id", "current_stock"])
        for pid in product_ids:
            writer.writerow([pid, random.randint(100, 1000)])


if __name__ == "__main__":  # pragma: no cover
    generate_sample_data(Path(__file__).resolve().parents[1] / "data")

