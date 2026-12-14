"""Multi-block env-file parser for endpoint configs.

The user's env file may hold several endpoint blocks in sequence::

    url = https://reseller.example/v1
    api_key = ...
    model = model-a
    model = model-b
    url = https://other.example/v1
    api_key = ...
    model = model-c

``select_block`` picks the block whose model list contains the requested
model (name matched loosely: case, dots and dashes ignored) and returns the
flat {base_url, api_key, model} dict the rest of the code expects.  Flat
single-block files (``base_url=`` / ``api_key=`` / ``model=``) parse as one
block.

The API key is returned in memory only; nothing here writes or prints it.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Dict, List, Optional

_URL_KEYS = ("url", "base_url", "baseurl", "endpoint", "openai_base_url")


def _norm(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.lower())


def parse_blocks(path: Path) -> List[Dict]:
    """Parse a KEY=VALUE file into endpoint blocks (values in memory only)."""
    path = Path(path)
    if not path.exists():
        raise FileNotFoundError("env file not found: %s" % path)
    blocks: List[Dict] = []
    current: Dict = {"base_url": None, "api_key": None, "models": []}
    for line in path.read_text(encoding="utf8", errors="ignore").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        key, value = s.split("=", 1)
        key = key.strip().lower()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        if not value:
            continue
        if key in _URL_KEYS:
            if current["base_url"] and current["models"]:
                blocks.append(current)
                current = {"base_url": None, "api_key": None, "models": []}
            current["base_url"] = value
        elif key in ("api_key", "apikey", "token"):
            current["api_key"] = value
        elif key in ("model", "openai_model"):
            current["models"].append(value)
    if current["base_url"] and current["models"]:
        blocks.append(current)
    return blocks


def available_models(path: Path) -> List[str]:
    return [m for b in parse_blocks(path) for m in b["models"]]


def select_block(path: Path, model_hint: Optional[str] = None) -> Dict[str, str]:
    """Return {base_url, api_key, model} for the block matching ``model_hint``.

    Without a hint, exactly one block with exactly one model must exist.
    Errors name the available models, never the key.
    """
    blocks = parse_blocks(path)
    if not blocks:
        raise SystemExit("env file %s has no url/api_key/model block" % path)
    flat = [b for b in blocks if len(b["models"]) == 1]
    if model_hint:
        want = _norm(model_hint)
        hits = [b for b in blocks if any(_norm(m) == want for m in b["models"])]
        if not hits:
            raise SystemExit("model %r not found in %s; available: %s"
                             % (model_hint, path, ", ".join(available_models(path))))
        if len(hits) > 1:
            raise SystemExit("model %r matches more than one endpoint block in %s"
                             % (model_hint, path))
        block = hits[0]
        block = dict(block)
        block["model"] = next(m for m in block["models"]
                              if _norm(m) == want)
        return {"base_url": block["base_url"], "api_key": block["api_key"],
                "model": block["model"]}
    if len(blocks) == 1 and len(flat) == 1:
        return {"base_url": blocks[0]["base_url"], "api_key": blocks[0]["api_key"],
                "model": blocks[0]["models"][0]}
    raise SystemExit("env file %s holds several models (%s); pass --model to pick one"
                     % (path, ", ".join(available_models(path))))
