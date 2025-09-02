# Inventory Thesis

## Setup

### Using Conda
```
setup_conda.bat
```

### Using venv
```
setup_venv.bat
```

Select the `proj-kernel` kernel in VS Code.

## Flask App
Run from `inventory_flask`:
```
python app.py
```
Upload CSVs via `/upload`. Metrics at `/metrics` and recommendations at `/recommendations`.

Models saved to `models/`, figures to `reports/final_figures/`, tables to `reports/final_tables/`.

## Troubleshooting
If kernel missing, ensure the environment was created and VS Code interpreter points to `conda-env/python.exe`.
