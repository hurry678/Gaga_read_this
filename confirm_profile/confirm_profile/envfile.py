"""Small KEY=VALUE env-file loader that never prints secret values."""
from __future__ import annotations

from pathlib import Path
from typing import Dict


def _unquote(value: str) -> str:
    v = value.strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in {"'", '"'}:
        return v[1:-1]
    return v


def load_env_config(path: Path) -> Dict[str, str]:
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError("env file not found: %s" % path)
    raw = {}
    for line in path.read_text(encoding="utf8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        key, value = s.split("=", 1)
        raw[key.strip().lower()] = _unquote(value)
    base_url = (raw.get("base_url") or raw.get("baseurl") or raw.get("endpoint")
                or raw.get("openai_base_url"))
    api_key = raw.get("api_key") or raw.get("apikey") or raw.get("token")
    model = raw.get("model") or raw.get("openai_model")
    out = {}
    if base_url:
        out["base_url"] = base_url
    if api_key:
        out["api_key"] = api_key
    if model:
        out["model"] = model
    return out
