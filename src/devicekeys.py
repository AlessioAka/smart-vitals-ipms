"""One key per device (Week 10: least privilege).

Before, every phone shared ONE device key, so a single stolen phone could send
readings for every patient on the ward. Now each device gets its own key, made
from the master DEVICE_KEY (kept in .env) and the patient the device belongs to:

    key for P001 = HMAC-SHA256(DEVICE_KEY, "P001"), first 32 hex characters

The API works the same key out again and compares. A device sends two headers:
    X-Device-Id:  P001
    X-Device-Key: <its key>
and may only send readings for P001 (anything else is a 403).

This file is shared by the API and the simulator (both images copy it), so the
two always agree on how a key is made.
"""
import hashlib
import hmac


def key_for(master_key: str, device_id: str) -> str:
    return hmac.new(master_key.encode(), device_id.encode(), hashlib.sha256).hexdigest()[:32]


if __name__ == "__main__":
    # python -m src.devicekeys P001   -> prints that device's key (for curl / Postman tests)
    import os
    import sys

    from src import config  # noqa: F401  (reads .env so DEVICE_KEY is the one the API uses)
    for pid in sys.argv[1:] or ["P001"]:
        print(pid, key_for(os.environ.get("DEVICE_KEY", "dev-device-key"), pid))
