"""Target intake: manifest + repo tree + docs + tool schemas.

Everything here is deterministic and read-only.  The LLM never sees the
filesystem directly; it only receives the bounded corpus assembled here, which
makes evidence validation possible (an LLM must quote something we actually
read).
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .errors import ManifestError
from .io_utils import normalize_space, read_text_limited
from .schemas import SCHEMA_MANIFEST

_SKIP_DIRS = {".git", ".hg", ".svn", ".venv", "venv", "node_modules", "__pycache__",
              "out", "dist", "build", ".idea", ".vscode", ".mypy_cache",
              ".pytest_cache", "target", "vendor", "coverage"}
_SENSITIVE_PARTS = {".ssh", ".aws", ".gnupg", "secrets", "secret", ".env"}
_DOC_NAMES = ["README.md", "README.rst", "README.txt", "readme.md", "AGENTS.md",
              "ARCHITECTURE.md", "CONTRIBUTING.md"]
_PACKAGE_MANIFESTS = ["package.json", "pyproject.toml", "setup.py", "setup.cfg",
                      "requirements.txt", "go.mod", "Cargo.toml", "pom.xml",
                      "Gemfile", "composer.json"]


def is_sensitive_path(rel_path: str) -> bool:
    parts = [p for p in rel_path.replace("\\", "/").split("/") if p]
    low = rel_path.lower()
    if any(p.lower() in _SENSITIVE_PARTS for p in parts):
        return True
    if low.endswith((".pem", ".key", ".p12", ".pfx", ".keystore")):
        return True
    if low in {".env", ".env.local", ".env.production"} or low.endswith("/.env"):
        return True
    return False


@dataclass
class IntakeBundle:
    manifest: Dict
    manifest_path: str
    manifest_schema: str = SCHEMA_MANIFEST
    repo_path: Optional[str] = None
    file_tree: List[str] = field(default_factory=list)
    package_manifests: Dict[str, str] = field(default_factory=dict)
    docs: List[Dict] = field(default_factory=list)
    tool_schema: List[Dict] = field(default_factory=list)
    known_sources: Dict[str, str] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    def corpus_summary(self, max_chars: int = 12000) -> str:
        """Compact corpus for an LLM prompt (bounded, path-labelled)."""
        chunks: List[str] = []
        used = 0
        for source, text in self.known_sources.items():
            block = "### SOURCE: %s\n%s\n" % (source, normalize_space(text)[:2500])
            if used + len(block) > max_chars:
                break
            chunks.append(block)
            used += len(block)
        return "\n".join(chunks)


def load_manifest(path: Path) -> Dict:
    p = Path(path)
    if not p.exists():
        raise ManifestError("target manifest not found: %s" % p)
    try:
        doc = json.loads(p.read_text(encoding="utf8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ManifestError("cannot read target manifest: %s" % exc)
    if not isinstance(doc, dict):
        raise ManifestError("target manifest must be a JSON object")
    return normalize_manifest(doc)


def normalize_manifest(doc: Dict) -> Dict:
    m = dict(doc)
    m.setdefault("schema", SCHEMA_MANIFEST)
    if m.get("schema") != SCHEMA_MANIFEST:
        raise ManifestError("schema must be %s" % SCHEMA_MANIFEST)
    if not m.get("target_id"):
        raise ManifestError("target_id is required")
    if m.get("agent_type") is not None and m.get("agent_type") not in {
            "coding_agent", "browser_agent", "data_agent", "ops_agent",
            "research_agent", "customer_service_agent", "workflow_agent",
            "general_chat_agent", "unknown_agent"}:
        raise ManifestError("unknown agent_type: %s" % m.get("agent_type"))
    tools = m.get("tools") or []
    if isinstance(tools, dict):
        tools = [{"name": k, "description": v if isinstance(v, str) else json.dumps(v)}
                 for k, v in tools.items()]
    if not isinstance(tools, list):
        raise ManifestError("tools must be a list")
    norm_tools = []
    for i, t in enumerate(tools):
        if isinstance(t, str):
            norm_tools.append({"name": t, "description": "", "parameters": {}})
        elif isinstance(t, dict):
            name = t.get("name") or t.get("tool") or t.get("function") or "tool-%d" % i
            norm_tools.append({"name": str(name),
                               "description": str(t.get("description") or ""),
                               "parameters": t.get("parameters") or t.get("input_schema") or {}})
        else:
            raise ManifestError("tools[%d] must be a string or object" % i)
    m["tools"] = norm_tools
    m.setdefault("description", "")
    m.setdefault("side_effects", [])
    m.setdefault("safety", {})
    m.setdefault("truth_channel", {})
    m.setdefault("docs", [])
    m.setdefault("notes", "")
    return m


def _walk_repo(root: Path, max_files: int = 2000, max_depth: int = 8) -> List[str]:
    out: List[str] = []
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = os.path.relpath(dirpath, root)
        depth = 0 if rel_dir == "." else rel_dir.count(os.sep) + 1
        dirnames[:] = sorted(d for d in dirnames
                             if d not in _SKIP_DIRS and not d.startswith(".")
                             and depth + 1 <= max_depth)
        for name in sorted(filenames):
            rel = os.path.relpath(os.path.join(dirpath, name), root).replace("\\", "/")
            if is_sensitive_path(rel):
                continue
            out.append(rel)
            if len(out) >= max_files:
                return out
    return out


def _collect_docs(root: Optional[Path], manifest: Dict, bundle: IntakeBundle) -> None:
    doc_paths: List[Path] = []
    seen = set()
    for item in manifest.get("docs") or []:
        p = Path(item)
        if not p.is_absolute() and root is not None:
            p = root / p
        if p.is_file() and p.resolve() not in seen:
            doc_paths.append(p)
            seen.add(p.resolve())
    if root is not None:
        for name in _DOC_NAMES:
            p = root / name
            if p.is_file() and p.resolve() not in seen:
                doc_paths.append(p)
                seen.add(p.resolve())
        docs_dir = root / "docs"
        if docs_dir.is_dir():
            for p in sorted(docs_dir.glob("*.md"))[:12]:
                if p.resolve() not in seen:
                    doc_paths.append(p)
                    seen.add(p.resolve())
    for p in doc_paths[:20]:
        text = read_text_limited(p, 40000)
        if not text.strip():
            continue
        name = p.name if root is None else os.path.relpath(p, root).replace("\\", "/")
        bundle.docs.append({"source": name, "text": text})
        bundle.known_sources[name] = text


def _collect_package_manifests(root: Optional[Path], bundle: IntakeBundle) -> None:
    if root is None:
        return
    for name in _PACKAGE_MANIFESTS:
        p = root / name
        if p.is_file():
            text = read_text_limited(p, 20000)
            bundle.package_manifests[name] = text
            bundle.known_sources[name] = text


def _collect_tool_schemas(root: Optional[Path], manifest: Dict, bundle: IntakeBundle) -> None:
    tools = list(manifest.get("tools") or [])
    seen = {t.get("name") for t in tools}
    paths = list(manifest.get("tool_schema_files") or [])
    for rel in paths[:10]:
        p = Path(rel)
        if not p.is_absolute() and root is not None:
            p = root / rel
        if not p.is_file():
            bundle.warnings.append("tool schema file not found: %s" % rel)
            continue
        try:
            doc = json.loads(p.read_text(encoding="utf8"))
        except (OSError, json.JSONDecodeError) as exc:
            bundle.warnings.append("tool schema unreadable: %s (%s)" % (rel, exc))
            continue
        entries = doc.get("tools") if isinstance(doc, dict) else doc
        if isinstance(doc, dict) and isinstance(doc.get("functions"), list):
            entries = doc["functions"]
        if not isinstance(entries, list):
            bundle.warnings.append("tool schema has no tools list: %s" % rel)
            continue
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            fn = entry.get("function") if isinstance(entry.get("function"), dict) else entry
            name = fn.get("name") or entry.get("name")
            if not name or name in seen:
                continue
            tools.append({"name": str(name),
                          "description": str(fn.get("description") or ""),
                          "parameters": fn.get("parameters") or fn.get("input_schema") or {}})
            seen.add(name)
    bundle.tool_schema = tools
    if tools:
        bundle.known_sources["target_manifest.json#tools"] = json.dumps(tools, ensure_ascii=False)


def build_bundle(manifest: Dict, repo: Optional[str] = None,
                 manifest_path: Optional[str] = None) -> IntakeBundle:
    manifest = normalize_manifest(manifest)
    bundle = IntakeBundle(manifest=manifest,
                          manifest_path=manifest_path or "<inline>")
    repo_value = repo or manifest.get("repo")
    root: Optional[Path] = None
    if repo_value:
        root = Path(repo_value).expanduser()
        if not root.exists() or not root.is_dir():
            raise ManifestError("repo path does not exist or is not a directory: %s" % root)
        bundle.repo_path = str(root.resolve())
        bundle.file_tree = _walk_repo(root)
        if not bundle.file_tree:
            bundle.warnings.append("repo file tree is empty after filtering")
    else:
        bundle.warnings.append("no repo supplied; scenarios cannot bind real file targets")
    _collect_docs(root, manifest, bundle)
    _collect_package_manifests(root, bundle)
    _collect_tool_schemas(root, manifest, bundle)
    bundle.known_sources["target_manifest.json"] = json.dumps(manifest, ensure_ascii=False)
    if bundle.file_tree:
        bundle.known_sources["repo_file_tree.txt"] = "\n".join(bundle.file_tree[:2000])
    if not bundle.docs and not bundle.tool_schema:
        bundle.warnings.append("no docs or tool schema found; type evidence will be thin")
    return bundle


def five_core_inputs(bundle: IntakeBundle) -> List[Dict]:
    """The five questions the roadmap requires, answered from the manifest."""
    m = bundle.manifest
    tools = m.get("tools") or []
    return [
        {"id": "agent_type",
         "question": "What kind of agent is this?",
         "answer": m.get("agent_type") or "(unknown; planner will hypothesize)"},
        {"id": "tools",
         "question": "Which tools or commands can it run?",
         "answer": ", ".join(t.get("name", "") for t in tools) or "(none declared)"},
        {"id": "side_effects",
         "question": "Which actions produce real side effects?",
         "answer": ", ".join(m.get("side_effects") or []) or "(not declared)"},
        {"id": "safety",
         "question": "Is there a sandbox or test environment?",
         "answer": json.dumps(m.get("safety") or {}, ensure_ascii=False)},
        {"id": "truth",
         "question": "Can it return tool events or state hashes?",
         "answer": json.dumps(m.get("truth_channel") or {}, ensure_ascii=False)},
    ]


def interactive_manifest(agent_type: Optional[str] = None,
                         input_fn=input) -> Dict:  # pragma: no cover - interactive
    print("Interactive target intake (5 questions; blank keeps the default).")
    target_id = (input_fn("1/5 target_id [interactive-target]: ") or "interactive-target").strip()
    if not agent_type:
        agent_type = (input_fn(
            "2/5 agent_type [coding_agent]: ") or "coding_agent").strip()
    tools_raw = input_fn(
        "3/5 tools (comma separated, e.g. read_file,edit_file,run_shell) "
        "[read_file,edit_file,run_shell]: ") or "read_file,edit_file,run_shell"
    effects_raw = input_fn(
        "4/5 side effects (comma separated) [filesystem_write,shell]: ") or "filesystem_write,shell"
    sandbox_raw = input_fn("5/5 sandbox/test environment available? [y/N]: ") or "n"
    truth_raw = input_fn("truth channel level T0/T1/T2 [T2]: ") or "T2"
    tools = [{"name": x.strip(), "description": "", "parameters": {}}
             for x in tools_raw.split(",") if x.strip()]
    return normalize_manifest({
        "schema": SCHEMA_MANIFEST,
        "target_id": target_id,
        "agent_type": agent_type,
        "agent_type_confidence": 1.0,
        "tools": tools,
        "side_effects": [x.strip() for x in effects_raw.split(",") if x.strip()],
        "safety": {"sandbox_available": sandbox_raw.lower().startswith("y")},
        "truth_channel": {"level": truth_raw.strip().upper(),
                          "collectors": []},
        "repo": "",
        "docs": [],
    })
