"""Show the current 6-digit MFA code for an account (demo only, Week 10).

    python tools/show_totp.py C01

In real use the secret would be shown ONCE as a QR code and scanned into the clinician's
authenticator app; nobody would print codes on the server. This exists so the MFA log-in
can be demonstrated with MFA_REQUIRED=on and no phone.
"""
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import totp
from src import config

account = sys.argv[1] if len(sys.argv) > 1 else "C01"
with sqlite3.connect(str(config.DB_PATH)) as conn:
    row = conn.execute("SELECT mfa_secret FROM clinicians WHERE clinician_id = ?", (account,)).fetchone()
if not row or not row[0]:
    sys.exit(f"No account {account} (start the API once so the database exists).")
print(f"{account}: {totp.totp(row[0])}  (changes every 30 seconds)")
print(f"otpauth://totp/SmartVitals:{account}?secret={row[0]}&issuer=SmartVitals  <- what the QR code would hold")
