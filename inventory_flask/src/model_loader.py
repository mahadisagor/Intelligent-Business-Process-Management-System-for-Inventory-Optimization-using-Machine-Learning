from joblib import load
import os

_RF = _XGB = None


def get_models():
    """Load and cache RF and XGB models if available."""
    global _RF, _XGB
    if _RF is None and _XGB is None:
        rf_path = os.path.join(os.getcwd(), "6_Data", "rf_best_model.joblib")
        xgb_path = os.path.join(os.getcwd(), "6_Data", "xgb_best_model.joblib")
        if os.path.exists(rf_path):
            _RF = load(rf_path)
        if os.path.exists(xgb_path):
            _XGB = load(xgb_path)
    return _RF, _XGB
