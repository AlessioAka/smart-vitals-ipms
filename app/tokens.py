"""Login tokens as JSON Web Tokens, HS256 (Week 10).

A JWT is three base64url parts joined by dots:  header.claims.signature

    header    {"alg": "HS256", "typ": "JWT"}
    claims    {"sub": "C01", "role": "clinician", "iat": ..., "exp": ..., "jti": ...}
    signature HMAC-SHA256(SECRET_KEY, "header.claims")

Anyone can READ the claims (they are only base64), so nothing secret goes in them.
Nobody can CHANGE them without the SECRET_KEY, because the signature would no longer match.

Written by hand (about 40 lines) instead of adding a library, so every step can be
explained in the demo. Three checks people often forget are here:
  * the algorithm in the header must be HS256 - a token saying "alg": "none" is refused
  * the signature is compared with hmac.compare_digest (same time for every wrong guess)
  * "exp" is always checked: a token lasts TOKEN_MINUTES (15), not a whole shift
"jti" is a random ID per token, so one token can be revoked on log-out (app/db.py).
"""
import base64
import binascii
import hashlib
import hmac
import json
import secrets
import time


class TokenError(Exception):
    """The token is broken, forged, or expired. The message says which (logged, never shown)."""


def _b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def _compact(obj: dict) -> bytes:
    return json.dumps(obj, separators=(",", ":"), sort_keys=True).encode()


_HEADER = _b64(_compact({"alg": "HS256", "typ": "JWT"}))


def _sign(secret: str, signing_input: str) -> bytes:
    return hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()


def make(claims: dict, secret: str, minutes: int, now: float | None = None) -> str:
    now = int(time.time() if now is None else now)
    body = {**claims, "iat": now, "exp": now + minutes * 60, "jti": secrets.token_hex(8)}
    signing_input = f"{_HEADER}.{_b64(_compact(body))}"
    return f"{signing_input}.{_b64(_sign(secret, signing_input))}"


def read(token: str, secret: str, now: float | None = None) -> dict:
    """The claims of a valid token, or TokenError."""
    try:
        header_b64, claims_b64, sig_b64 = token.split(".")
        header = json.loads(_unb64(header_b64))
        claims = json.loads(_unb64(claims_b64))
        sig = _unb64(sig_b64)
    except (ValueError, binascii.Error, UnicodeDecodeError):
        raise TokenError("not a JWT") from None
    if not isinstance(header, dict) or header.get("alg") != "HS256":
        raise TokenError("algorithm must be HS256")      # blocks the "alg": "none" trick
    if not hmac.compare_digest(sig, _sign(secret, f"{header_b64}.{claims_b64}")):
        raise TokenError("bad signature")
    if not isinstance(claims, dict) or not isinstance(claims.get("exp"), int):
        raise TokenError("no expiry")
    if claims["exp"] <= (time.time() if now is None else now):
        raise TokenError("expired")
    return claims
