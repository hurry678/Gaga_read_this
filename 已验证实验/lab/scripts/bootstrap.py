"""Rebuild the frozen environment from Python 3.12."""
import subprocess
import sys
from pathlib import Path

if sys.version_info[:2] != (3, 12):
    raise SystemExit("Run this script with Python 3.12")
root = Path(__file__).resolve().parents[1]
vendor = root / "third_party/tau2"
def run(args, cwd=root):
    subprocess.run(args, cwd=cwd, check=True)
if not (root / ".venv").exists():
    run([sys.executable, "-m", "venv", ".venv"])
if not vendor.exists():
    run(["git", "clone", "--filter=blob:none", "--no-checkout",
         "https://github.com/sierra-research/tau2-bench.git", str(vendor)])
run(["git", "sparse-checkout", "set", "src", "data/tau2/domains/airline", "data/tau2/domains/retail"], vendor)
run(["git", "checkout", "--detach", "0c69df456a96aa76a1162591574dad9c427a34d7"], vendor)
run([str(root / ".venv/bin/python"), "-m", "pip", "install", "-r", "requirements.lock.txt"])
