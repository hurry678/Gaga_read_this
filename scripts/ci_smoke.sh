#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
RUN_ID="ci-$(date +%Y%m%d-%H%M%S)"
RUN_DIR="out/ci/${RUN_ID}"

python3 -m unittest discover -s tests -q

python3 -m confirm_profile.cli run \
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

python3 -m confirm_profile.cli index \
  --runs "${RUN_DIR}" \
  --out "out/ci/${RUN_ID}-index"

python3 -m confirm_profile.cli dashboard \
  --index "out/ci/${RUN_ID}-index/runs.sqlite" \
  --out "out/ci/${RUN_ID}-dashboard"

python3 -m confirm_profile.cli gate \
  --run "${RUN_DIR}" \
  --max-confirmed-violations 6 \
  --require-truth \
  --out "out/ci/${RUN_ID}-gate"

echo "CI smoke passed: ${RUN_DIR}"
