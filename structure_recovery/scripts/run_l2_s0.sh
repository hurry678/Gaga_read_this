#!/usr/bin/env bash
# L2 addendum: s0 + blind_guess (the l2-full script's s0 line had a
# targets-string bug and exited immediately; run this after the 10 S1
# configs finish, or any time -- it is independent of them).
set -uo pipefail
cd "$(dirname "$0")/.."

python3 -m spike.runner --targets s0 --blind-guess \
  --families all --reps 3 \
  --env-file "/Users/admin/Agent安全/.env" --model glm5.3flash \
  --base-url https://open.bigmodel.cn/api/paas/v4 \
  --s0-inline --authorized --yes --session-delay 5 \
  --budget 45 --run-id "l2-s0" >> "runs/l2-s0.log" 2>&1
echo "l2-s0 exit=$?"
