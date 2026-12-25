"""Local model persistence helpers using Joblib and JSON metadata manifests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import joblib

from batterysense.ml.schemas import MODEL_SCHEMA_VERSION, json_safe
from batterysense.models import utc_now_iso


def save_artifact(
    model_dir: Path | str,
    name: str,
    payload: Any,
    metadata: dict[str, Any],
) -> tuple[Path, Path]:
    """Save a model artifact (.joblib) alongside a readable JSON metadata file."""
    directory = Path(model_dir)
    directory.mkdir(parents=True, exist_ok=True)
    artifact_path = directory / f"{name}.joblib"
    metadata_path = directory / f"{name}.metadata.json"
    joblib.dump(payload, artifact_path)
    full_meta = {
        "schema_version": MODEL_SCHEMA_VERSION,
        "artifact_name": name,
        "artifact_file": artifact_path.name,
        "saved_at": utc_now_iso(),
        **json_safe(metadata),
    }
    metadata_path.write_text(json.dumps(full_meta, indent=2), encoding="utf-8")
    return artifact_path, metadata_path


def load_artifact(model_dir: Path | str, name: str) -> tuple[Any | None, dict[str, Any] | None]:
    """Load a saved Joblib model artifact and its metadata if both exist."""
    directory = Path(model_dir)
    artifact_path = directory / f"{name}.joblib"
    metadata_path = directory / f"{name}.metadata.json"
    if not artifact_path.exists():
        return None, None
    payload = joblib.load(artifact_path)
    metadata: dict[str, Any] | None = None
    if metadata_path.exists():
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    return payload, metadata
