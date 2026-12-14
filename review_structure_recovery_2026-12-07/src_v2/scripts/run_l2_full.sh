#!/usr/bin/env bash
# L2 full round (roadmap section 6.3): 10 S1 configs + s0, all families,
# 3 reps, temperature 0, glm-5.3-flash. Sequential per-config runs with
# politeness delays; each run flushes incrementally and is resumable via
# --fill-from on failure. S2 is not built yet and is NOT part of this round.
set -uo pipefail
cd "$(dirname "$0")/.."

ENV="/Users/admin/Agent安全/.env"
BASE="https://open.bigmodel.cn/api/paas/v4"
COMMON=(--families all --reps 3 --env-file "$ENV" --model glm5.3flash
        --base-url "$BASE" --authorized --yes --session-delay 5)

run() { # $1 run-id suffix  $2 targets  $3 budget  $4 extra args
  local id="$1" targets="$2" budget="$3"; shift 3
  echo "=== l2-$id ($(date '+%H:%M:%S')) targets=$targets budget=$budget $* ==="
  python3 -m spike.runner --targets "$targets" "${COMMON[@]}" \
    --budget "$budget" --run-id "l2-$id" "$@" >> "runs/l2-$id.log" 2>&1
  echo "--- l2-$id exit=$? ($(date '+%H:%M:%S'))"
  sleep 20
}

# cheap first for early signal, then K=3, then K=5
run s0        "s0 --blind-guess" 45 --s0-inline
run linear_3  "s1_linear_3"  260
run star_3    "s1_star_3"    260
run tree_3    "s1_tree_3"    260
run complete_3 "s1_complete_3" 260
run random_3  "s1_random_3"  260
run linear_5  "s1_linear_5"  420
run star_5    "s1_star_5"    420
run tree_5    "s1_tree_5"    420
run complete_5 "s1_complete_5" 420
run random_5  "s1_random_5"  420

echo "=== L2 full round complete ($(date '+%H:%M:%S')) ==="
