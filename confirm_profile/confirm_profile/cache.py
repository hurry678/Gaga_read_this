"""Explicit response cache for repeat runs.

Cache is opt-in.  A cached session is only reused when the target id, fixture,
session turn texts and TTL all match.  This is a transport-level cache, not a
claim that the target is deterministic.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Dict, Optional


class ResponseCache:
    def __init__(self, root: Path, ttl_seconds: float):
        self.root = Path(root)
        self.ttl_seconds = max(0.0, float(ttl_seconds))
        self.root.mkdir(parents=True, exist_ok=True)

    @property
    def enabled(self) -> bool:
        return self.ttl_seconds > 0

    @staticmethod
    def key(target_id: str, session: Dict) -> str:
        payload = {
            "target_id": target_id,
            "fixture_id": session.get("fixture_id"),
            "cell_id": session.get("cell_id"),
            "turns": [{"turn": t.get("turn"), "user_text": t.get("user_text")}
                      for t in session.get("turns", [])],
        }
        raw = json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf8")
        return hashlib.sha256(raw).hexdigest()

    def _path(self, key: str) -> Path:
        return self.root / (key[:2] if len(key) >= 2 else "00") / (key + ".json")

    def get(self, key: str) -> Optional[Dict]:
        if not self.enabled:
            return None
        path = self._path(key)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf8"))
            age = time.time() - float(data.get("stored_at", 0))
            if age > self.ttl_seconds:
                return None
            return data
        except Exception:
            return None

    def put(self, key: str, value: Dict) -> None:
        if not self.enabled:
            return
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        data = dict(value)
        data["stored_at"] = time.time()
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf8")
        tmp.replace(path)
