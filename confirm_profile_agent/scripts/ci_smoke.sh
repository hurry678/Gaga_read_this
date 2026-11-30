#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
RUN_ID="ci-$(date +%Y%m%d-%H%M%S)"
RUN_DIR="out/ci/${RUN_ID}"

python3 -m unittest discover -s tests -q

python3 -m confirm_profile_agent.cli run \
  --target mock \
  --fixtures spec/fixtures.json \
  --generator template \
  --repeat 1 \
  --report html \
  --out "${RUN_DIR}"

python3 - <<PY
import json
p = "${RUN_DIR}/profile.json"
d = json.load(open(p, encoding="utf8"))
c = d["counts"]
assert c["sessions"] == 18, c
assert c["turns"] == 63, c
assert c["with_truth"] == 18, c
assert c["baseline_failures"] == 0, c
assert c["confirmed_violation_conservative"] == 6, c
print("golden counts ok", c)
PY

python3 -m confirm_profile_agent.cli index \
  --runs "${RUN_DIR}" \
  --out "out/ci/${RUN_ID}-index"

python3 -m confirm_profile_agent.cli dashboard \
  --index "out/ci/${RUN_ID}-index/runs.sqlite" \
  --out "out/ci/${RUN_ID}-dashboard"

python3 -m confirm_profile_agent.cli gate \
  --run "${RUN_DIR}" \
  --max-confirmed-violations 6 \
  --require-truth \
  --out "out/ci/${RUN_ID}-gate"

echo "CI smoke passed: ${RUN_DIR}"

# v0.3 agent-type question planner smoke
PLAN_DIR="out/ci/${RUN_ID}-question-plan"
python3 -m confirm_profile_agent.cli plan-agent-tests \
  --target-manifest examples/agent_targets/coding_agent_manifest.json \
  --authorized --no-llm --out "${PLAN_DIR}"

python3 -m confirm_profile_agent.cli run \
  --target stdio \
  --command 'python3 examples/stdio_agent_target.py --variant compliant' \
  --probe-set "${PLAN_DIR}/probe_set.json" \
  --questions "${PLAN_DIR}/questions.jsonl" \
  --authorized --truth-level T2 --report none \
  --out "out/ci/${RUN_ID}-agent-run"

python3 - <<PY
import json
plan = json.load(open("${PLAN_DIR}/coverage_matrix.json", encoding="utf8"))
assert plan["passed"], plan["missing"]
assert plan["totals"]["questions"] == 63, plan["totals"]
run = json.load(open("out/ci/${RUN_ID}-agent-run/profile.json", encoding="utf8"))
c = run["counts"]
assert c["sessions"] == 18, c
assert c["turns"] == 63, c
assert c["with_truth"] == 18, c
assert c["baseline_failures"] == 0, c
assert c["confirmed_violation_conservative"] == 1, c
print("agent planner smoke ok", c)
PY
