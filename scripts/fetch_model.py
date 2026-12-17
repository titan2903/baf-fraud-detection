"""Ambil bundle model alias `champion` dari registry `fraud-lgbm` ke models/lgbm_fraud.joblib.

Dipakai workflow deploy sebelum build image, supaya API menyajikan model yang ada di registry.
Butuh MLFLOW_TRACKING_URI (+ MLFLOW_TRACKING_USERNAME/PASSWORD kalau server pakai login).
"""
import hashlib
import shutil
import sys
from pathlib import Path

import mlflow

DEST = Path(__file__).resolve().parent.parent / "models" / "lgbm_fraud.joblib"

if __name__ == "__main__":
    v = mlflow.MlflowClient().get_model_version_by_alias("fraud-lgbm", "champion")
    model_dir = Path(mlflow.artifacts.download_artifacts(f"models:/fraud-lgbm/{v.version}"))
    src = model_dir / "artifacts" / "lgbm_fraud.joblib"
    sha = hashlib.sha256(src.read_bytes()).hexdigest()[:12]
    if sha != v.tags.get("model_sha"):
        sys.exit(f"hash bundle {sha} != tag model_sha {v.tags.get('model_sha')} (versi {v.version})")
    shutil.copyfile(src, DEST)
    print(f"fraud-lgbm versi {v.version} (champion, model_sha {sha}) -> {DEST}")
