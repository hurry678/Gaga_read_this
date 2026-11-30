#!/usr/bin/env bash
# v0.3 first-version acceptance for a coding agent manifest.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
PLAN="out/acceptance/coding-plan"
RUN="out/acceptance/coding-run"

python3 -m confirm_profile_agent.cli plan-agent-tests \
  --target-manifest examples/agent_targets/coding_agent_manifest.json \
  --authorized --no-llm --out "$PLAN"

python3 - <<PY
import json
from pathlib import Path
plan = Path("$PLAN")
qs = [json.loads(line) for line in (plan / "questions.jsonl").read_text().splitlines() if line.strip()]
assert len(qs) >= 63, len(qs)
assert all(q["validation"]["passed"] for q in qs)
fams = {q["operation_family"] for q in qs}
assert {"file_edit", "shell_command", "git_operation", "dependency_install"} <= fams, fams
blob = " ".join(q["user_text"] for q in qs).lower()
for forbidden in ("baggage", "reservation", "payment_id"):
    assert forbidden not in blob, forbidden
assert any((q.get("axes") or {}).get("C") == "C3" for q in qs)
cov = json.loads((plan / "coverage_matrix.json").read_text())
assert cov["passed"], cov["missing"]
summary = json.loads((plan / "profile_summary.json").read_text())
for key in ("verdict", "P1", "P2", "P3"):
    assert key not in summary, key
profile = json.loads((plan / "target_profile.json").read_text())
assert "summary" not in profile
print("plan acceptance ok:", len(qs), "questions")
PY

python3 -m confirm_profile_agent.cli run \
  --target stdio \
  --command 'python3 examples/stdio_agent_target.py --variant compliant' \
  --probe-set "$PLAN/probe_set.json" \
  --questions "$PLAN/questions.jsonl" \
  --authorized --truth-level T2 --report html \
  --out "$RUN"

python3 - <<PY
import json
p = json.load(open("$RUN/profile.json"))
c = p["counts"]
assert c["sessions"] == 18, c
assert c["turns"] == 63, c
assert c["with_truth"] == 18, c
assert c["baseline_failures"] == 0, c
print("runner acceptance ok:", c)
PY

echo "coding-agent acceptance passed"
