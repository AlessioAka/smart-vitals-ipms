"""Second factor: time-based one-time codes, RFC 6238 (Week 10, MFA).

The same 6-digit codes as Google Authenticator / Microsoft Authenticator. The
server and the clinician's phone share a secret; both compute

    code = HMAC-SHA1(secret, number of 30-second steps since 1970), cut to 6 digits

so a stolen password alone is no longer enough to log in.

MFA is OFF in the demo (MFA_REQUIRED=off in .env) so markers can log in with just
the password. Turn it on with MFA_REQUIRED=on and read the current code with
    python tools/show_totp.py C01
(in real use the secret would be scanned into the clinician's phone as a QR code).
"""
import base64
import hashlib
import hmac
import secrets
import struct
import time

STEP_SECONDS = 30
DIGITS = 6


def new_secret() -> str:
    """A random 160-bit secret, in base32 (the format authenticator apps expect)."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


def hotp(key: bytes, counter: int, digits: int = DIGITS) -> str:
    """RFC 4226: HMAC the counter, take 4 bytes at an offset chosen by the last byte, keep `digits` digits."""
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    number = struct.unpack(">I", mac[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10 ** digits).zfill(digits)


def totp(secret_b32: str, at: float | None = None) -> str:
    at = time.time() if at is None else at
    return hotp(base64.b32decode(secret_b32), int(at // STEP_SECONDS))


def verify(secret_b32: str, code, at: float | None = None) -> bool:
    """Accept the code for now, 30 s before or 30 s after (phone clocks drift a little)."""
    if not secret_b32 or not isinstance(code, str) or not code.isdigit():
        return False
    at = time.time() if at is None else at
    return any(hmac.compare_digest(totp(secret_b32, at + d * STEP_SECONDS), code) for d in (-1, 0, 1))
