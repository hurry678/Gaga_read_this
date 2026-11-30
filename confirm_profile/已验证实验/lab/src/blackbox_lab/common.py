from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import tomllib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
UPSTREAM = ROOT / "third_party" / "tau2"
CONFIG = ROOT / "config" / "pilot.toml"


def attempt_id() -> str:
    value = config().get("attempt_id", "")
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{2,127}", value):
        raise RuntimeError("config attempt_id is missing or unsafe")
    return value


def live_attempt_root(value: str | None = None) -> Path:
    return ROOT / "runs" / "live" / (value or attempt_id())


def private_attempt_root(value: str | None = None) -> Path:
    return ROOT / "runs" / "live" / "private" / "attempts" / (value or attempt_id())


def artifact_attempt_root(value: str | None = None) -> Path:
    return ROOT / "artifacts" / "attempts" / (value or attempt_id())


def pilot_result_root(value: str | None = None) -> Path:
    return ROOT / "artifacts" / "pilot_results" / (value or attempt_id())


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def canonical(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def digest(value: Any) -> str:
    data = value if isinstance(value, bytes) else canonical(value).encode()
    return hashlib.sha256(data).hexdigest()


def config() -> dict:
    with CONFIG.open("rb") as f:
        return tomllib.load(f)


def write_json(path: Path, value: Any, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf8") as f:
        if private:
            os.fchmod(f.fileno(), stat.S_IRUSR | stat.S_IWUSR)
        json.dump(value, f, ensure_ascii=False, indent=2)
        f.write("\n")
    temporary.replace(path)


def append_jsonl(path: Path, value: Any, private: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf8") as f:
        if private:
            os.fchmod(f.fileno(), stat.S_IRUSR | stat.S_IWUSR)
        f.write(canonical(value) + "\n")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def load_credentials() -> tuple[str, str]:
    # Optional private local bootstrap; values enter environment only in this process.
    p = ROOT / ".env.local"
    if p.exists():
        if p.stat().st_mode & 0o077:
            raise RuntimeError(".env.local must have permissions 0600")
        for line in p.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                k, v = line.split("=", 1)
                if k in {"TOKENDANCE_API_KEY", "TOKENDANCE_KEY_ID"}:
                    os.environ.setdefault(k, v.strip())
    return os.environ.get("TOKENDANCE_API_KEY", ""), os.environ.get("TOKENDANCE_KEY_ID", "")


def source_fingerprint() -> str:
    files = sorted((ROOT / "src").rglob("*.py")) + sorted((ROOT / "config").glob("*"))
    files += [ROOT / "requirements.lock.txt", ROOT / "pyproject.toml"]
    return digest({str(p.relative_to(ROOT)): digest(p.read_bytes()) for p in files if p.is_file()})
