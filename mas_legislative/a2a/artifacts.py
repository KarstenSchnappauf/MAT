import os
from typing import Dict, Optional


def safe_join(base: str, *paths: str) -> str:
    path = os.path.abspath(os.path.join(base, *paths))
    if not path.startswith(os.path.abspath(base)):
        raise ValueError("invalid artifact path")
    return path


def artifact_uri(task_id: str, artifact_id: str) -> str:
    return f"/a2a/download/{task_id}/{artifact_id}"


def is_readable(path: str) -> bool:
    try:
        return os.path.exists(path) and os.access(path, os.R_OK)
    except Exception:
        return False


