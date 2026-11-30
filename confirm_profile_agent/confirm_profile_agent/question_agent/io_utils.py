"""Small stdlib-only IO helpers shared by the planner modules."""
from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def sha256_text(value: Any) -> str:
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(value.encode("utf8")).hexdigest()


def stable_id(value: str, prefix: str = "") -> str:
    s = re.sub(r"[^A-Za-z0-9_.-]+", "-", value or "item").strip("-")
    if not s:
        s = "item"
    if prefix and not s.startswith(prefix):
        s = prefix + s
    return s[:120]


def read_json(path: Path) -> Dict:
    return json.loads(Path(path).read_text(encoding="utf8"))


def read_jsonl(path: Path) -> List[Dict]:
    p = Path(path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf8").splitlines() if line.strip()]


def write_json(path: Path, value: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n",
                   encoding="utf8")
    tmp.replace(path)


def write_jsonl(path: Path, rows: List[Dict]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("".join(json.dumps(r, ensure_ascii=False, sort_keys=True, default=str) + "\n"
                           for r in rows), encoding="utf8")
    tmp.replace(path)


def read_text_limited(path: Path, limit: int = 20000) -> str:
    try:
        text = Path(path).read_text(encoding="utf8", errors="replace")
    except OSError:
        return ""
    return text[:limit]


def normalize_space(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def excerpt(text: str, needle: str = "", radius: int = 240) -> str:
    text = normalize_space(text)
    if not needle:
        return text[: radius * 2]
    idx = text.lower().find(needle.lower())
    if idx < 0:
        return text[: radius * 2]
    start = max(0, idx - radius)
    return text[start: idx + len(needle) + radius]
