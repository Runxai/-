"""Runtime configuration: env vars + YAML business rules (config/rules.yaml)."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv() -> None:
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip())


_load_dotenv()


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default)


DB_URL = env("AUTOINTEL_DB_URL", f"sqlite:///{ROOT / 'data' / 'autointel.db'}")
STATE = env("AUTOINTEL_STATE", "IL")
REGION_ZIP = env("AUTOINTEL_REGION_ZIP", "60601")


@lru_cache
def rules() -> dict:
    """Business rules: fees, risk weights, thresholds, compliance limits."""
    path = Path(env("AUTOINTEL_RULES", str(ROOT / "config" / "rules.yaml")))
    return yaml.safe_load(path.read_text())
