"""Local interactive setup. Never paste the key into chat or a shell command."""
import getpass
import os
from pathlib import Path

root = Path(__file__).resolve().parents[1]
key = getpass.getpass("TokenDance API key (hidden): ").strip()
key_id = input("Dedicated API Key ID (from TokenDance key management): ").strip()
if not key or not key_id or any(c in key + key_id for c in "\n\r"):
    raise SystemExit("Both values are required; no file written.")
path = root / ".env.local"
descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
os.fchmod(descriptor, 0o600)
with os.fdopen(descriptor, "w") as f:
    f.write("TOKENDANCE_API_KEY=" + key + "\nTOKENDANCE_KEY_ID=" + key_id + "\n")
print("Saved local credentials with permissions 0600. Key not displayed.")
