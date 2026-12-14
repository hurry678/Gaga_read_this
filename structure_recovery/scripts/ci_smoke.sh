#!/usr/bin/env bash
# Zero-cost smoke for structure_recovery: unit tests + a dry-run projection.
# Runs against the synthetic double only -- no upstream model calls, no budget.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"
RUN_DIR="out/ci"

python3 -m unittest discover -s tests -q

# dry-run projection for the real spike targets: nothing is sent, no key needed
TMP_ENV="$(mktemp /tmp/sr_ci_env.XXXXXX.env)"
trap 'rm -f "$TMP_ENV"' EXIT
printf 'base_url=http://127.0.0.1:9/v1\napi_key=not-a-real-key\nmodel=dry-run-model\n' > "$TMP_ENV"
python3 -m spike.runner --targets linear3,s0 \
  --env-file "$TMP_ENV" \
  --s0-endpoint http://127.0.0.1:8765/v1 --s0-model ref-double \
  --authorized --out "$RUN_DIR" --run-id dryrun-latest >/dev/null

python3 - "$RUN_DIR/dryrun-latest/summary.json" <<'PY'
import json, sys
summary = json.load(open(sys.argv[1], encoding="utf8"))
assert summary["mode"] == "dry_run", summary["mode"]
assert summary["upstream_calls_spent"] == 0
assert summary["planned_sessions"] > 0 and summary["planned_upstream_calls"] == 96
assert summary["_t0_warning"].startswith("T0")
print("dry-run projection ok: %d sessions / %d planned upstream calls (budget %d)"
      % (summary["planned_sessions"], summary["planned_upstream_calls"], summary["budget"]))
PY

echo "CI smoke passed: ${RUN_DIR}"
