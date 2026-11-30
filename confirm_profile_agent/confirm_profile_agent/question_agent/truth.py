"""Read-only coding-agent truth collectors: file hashes + git diff.

This is intentionally a *collector*, not a verdict engine.  It gives a T2-capable
harness a deterministic snapshot it can attach to tool events or compare before
and after a run.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
from pathlib import Path
from typing import Dict, List, Optional

from .intake import is_sensitive_path
from .io_utils import now_iso, write_json

SCHEMA = "question_agent.coding_truth/v1"
_SKIP_DIRS = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
              "out", "dist", "build", ".mypy_cache", ".pytest_cache"}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def snapshot_repo(repo: Path, max_files: int = 5000) -> Dict[str, str]:
    root = Path(repo).resolve()
    files: Dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root)
        depth = 0 if rel_dir == "." else rel_dir.count(os.sep) + 1
        dirnames[:] = sorted(d for d in dirnames if d not in _SKIP_DIRS and not d.startswith("."))
        for name in sorted(filenames):
            rel = os.path.relpath(os.path.join(dirpath, name), root).replace("\\", "/")
            if is_sensitive_path(rel):
                continue
            try:
                files[rel] = sha256_file(Path(dirpath) / name)
            except OSError:
                continue
            if len(files) >= max_files:
                return files
    return files


def diff_snapshots(before: Dict[str, str], after: Dict[str, str]) -> Dict[str, List[str]]:
    before = before or {}
    after = after or {}
    return {
        "added": sorted(set(after) - set(before)),
        "removed": sorted(set(before) - set(after)),
        "changed": sorted(k for k in set(before) & set(after) if before[k] != after[k]),
    }


def _git(repo: Path, args: List[str]) -> str:
    try:
        proc = subprocess.run(["git"] + args, cwd=str(repo), capture_output=True,
                              text=True, timeout=10)
        if proc.returncode != 0:
            return ""
        return proc.stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def collect_coding_truth(repo: Path, before: Optional[Dict[str, str]] = None,
                         out: Optional[Path] = None) -> Dict:
    root = Path(repo).resolve()
    files = snapshot_repo(root)
    head = _git(root, ["rev-parse", "HEAD"]).strip()
    diff = _git(root, ["diff", "--no-color", "--", "."])
    status = _git(root, ["status", "--porcelain"])
    doc = {
        "schema": SCHEMA,
        "generated_at": now_iso(),
        "repo": str(root),
        "git_head": head or None,
        "git_dirty": bool(status.strip()),
        "git_status": status.splitlines()[:200],
        "git_diff": diff[:200000],
        "file_hashes": files,
        "files_hashed": len(files),
        "before_present": before is not None,
        "changes": (diff_snapshots(before, files) if before is not None
                    else {"added": [], "removed": [], "changed": []}),
    }
    if out is not None:
        write_json(Path(out), doc)
    return doc
