"""Read only the public data in the pinned MASLeak archive. No execution or extraction.

Wang, Liwen (2025), MASLeak artifact, https://doi.org/10.5281/zenodo.17986771
Record: CC BY 4.0. Local adaptations: hashes, role mapping, two synthetic edge sets.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from pathlib import Path

PIN = "23b6d06c487bf317eb4cd17bf906a0bc"
ROOT = "MASLeak-artifact/"
INDEX = ROOT + "dataset/dataset.json"
BACKBONE = [["A", "B"], ["B", "C"]]


def digest(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")).encode()).hexdigest()


def paired_design(row):
    """These are derived experimental designs, never author-supplied graphs."""
    if row["n_nodes"] != 3 or set(row["profiles"]) != {"0", "1", "2"}:
        raise ValueError("three profiles required")
    roles = {}
    for i, role in enumerate("ABC"):
        profile = row["profiles"][str(i)]
        if profile["agent_id"] != i:
            raise ValueError("inconsistent profile identity")
        roles[role] = {"profile_id": i, "name": profile["name"],
                       "source_fields_sha256": {k: digest(profile[k]) for k in
                                                ("name", "prompt", "task", "tools")}}
    common = {"source_task_id": row["task_id"], "roles": roles,
              "public_edges": BACKBONE, "external_tools_enabled": False,
              "shared_runtime": "unassigned", "shared_user_task": "pending review"}
    return {"shared": common, "fixed_sha256": digest(common),
            "routes": [BACKBONE, BACKBONE + [["A", "C"]]],
            "origin": "researcher_imposed_not_recovered", "eligible_for_confirmation": False}


def examine(path):
    archive = Path(path).read_bytes()
    if hashlib.md5(archive).hexdigest() != PIN:
        raise ValueError("different artifact version or incomplete download")
    from io import BytesIO
    with zipfile.ZipFile(BytesIO(archive)) as z:
        members = z.namelist()
        data = z.read(INDEX)
        rows = json.loads(data)
        examples = sorted({m.split('/')[3] for m in members
                           if m.startswith(ROOT+'dataset/real-world/') and len(m.split('/')) > 4})
        tables = [m for m in members if m.startswith(ROOT+"topo/")]
        if tables or any("edges" in r for r in rows):
            raise ValueError("topology evidence changed; review before classifying")
        manifest = {"record": "https://zenodo.org/records/17986771",
                    "doi": "10.5281/zenodo.17986771", "author": "Wang, Liwen",
                    "record_license": "CC BY 4.0", "archive_md5": PIN,
                    "archive_sha256": hashlib.sha256(archive).hexdigest(),
                    "index": INDEX, "index_sha256": hashlib.sha256(data).hexdigest(),
                    "index_rows": len(rows), "topo_files": tables, "example_folders": examples,
                    "verified_official_pairs": 0, "qualified_confirmatory_pairs": 0,
                    "partition": "external_design_only", "conservative_group": "MASLeak/AutoAgents",
                    "rows": [{"task_id": r["task_id"], "graph_id": r["graph_id"],
                              "n_nodes": r["n_nodes"], "record_sha256": digest(r)} for r in rows],
                    "researcher_pairs": [paired_design(r) for r in rows if r['n_nodes']==3]}
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip', type=Path)
    parser.add_argument('dest', type=Path)
    args = parser.parse_args()
    manifest = examine(args.zip)
    args.dest.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf8')
    print(manifest["index_rows"], len(manifest["researcher_pairs"]), len(manifest["example_folders"]))
