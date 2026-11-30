"""Launch the authorized local campaign with a persistent log; no scheduler is created."""
from pathlib import Path
import os
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
if sys.version_info[:2] != (3, 12):
    raise SystemExit('Use the project .venv Python 3.12')
from blackbox_lab.common import now, write_json

folder = ROOT / 'runs/live'
folder.mkdir(parents=True, exist_ok=True)
status_path = folder / 'campaign_status.json'
if status_path.exists():
    import json
    state = json.loads(status_path.read_text())
    if state.get('status') == 'running':
        try:
            os.kill(state['pid'], 0)
        except ProcessLookupError:
            pass
        else:
            raise SystemExit('An existing campaign is running; inspect its status instead')
log_path = folder / 'campaign.log'
with log_path.open('ab', buffering=0) as log:
    os.fchmod(log.fileno(), 0o600)
    process = subprocess.Popen(
        [sys.executable, '-u', '-m', 'blackbox_lab.cli', 'campaign'], cwd=ROOT,
        stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
        start_new_session=True,
    )
write_json(folder / 'campaign_launch.json', {'pid': process.pid, 'launched_at': now(), 'log': str(log_path)})
print(f'Campaign launched: PID {process.pid}; log {log_path}')
