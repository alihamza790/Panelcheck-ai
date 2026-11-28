import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any

PASSWORD_ITERATIONS = 310_000
PASSWORD_SALT_BYTES = 16
ACCESS_TOKEN_SECONDS = 15 * 60
REFRESH_TOKEN_SECONDS = 7 * 24 * 60 * 60


def _b64encode(value: bytes) -> str:
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _jwt_secret() -> bytes:
    secret = os.environ.get("JWT_SECRET", "")
    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError("JWT_SECRET must be set to at least 32 characters.")
    return secret.encode("utf-8")


def hash_password(password: str) -> str:
    if not 8 <= len(password) <= 128:
        raise ValueError("Password must contain between 8 and 128 characters.")
    salt = secrets.token_bytes(PASSWORD_SALT_BYTES)
    password_hash = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PASSWORD_ITERATIONS
    )
    return "$".join(
        (
            "pbkdf2_sha256",
            str(PASSWORD_ITERATIONS),
            _b64encode(salt),
            _b64encode(password_hash),
        )
    )


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algorithm, iterations_text, salt_text, hash_text = stored_hash.split("$")
        iterations = int(iterations_text)
        if algorithm != "pbkdf2_sha256" or not 1 <= iterations <= 1_000_000:
            return False
        expected = _b64decode(hash_text)
        actual = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), _b64decode(salt_text), iterations
        )
    except (ValueError, TypeError, UnicodeEncodeError):
        return False
    return hmac.compare_digest(actual, expected)


def create_token(subject: int, token_version: int, token_type: str, lifetime: int) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": str(subject),
        "ver": token_version,
        "type": token_type,
        "iat": now,
        "exp": now + lifetime,
    }
    signing_input = f"{_b64encode(json.dumps(header, separators=(',', ':')).encode())}.{_b64encode(json.dumps(payload, separators=(',', ':')).encode())}"
    signature = hmac.new(_jwt_secret(), signing_input.encode("ascii"), hashlib.sha256).digest()
    return f"{signing_input}.{_b64encode(signature)}"


def decode_token(token: str, expected_type: str) -> dict[str, Any]:
    try:
        header_text, payload_text, signature_text = token.split(".")
        signing_input = f"{header_text}.{payload_text}"
        expected_signature = hmac.new(
            _jwt_secret(), signing_input.encode("ascii"), hashlib.sha256
        ).digest()
        if not hmac.compare_digest(_b64decode(signature_text), expected_signature):
            raise ValueError("Invalid token signature.")

        header = json.loads(_b64decode(header_text))
        payload = json.loads(_b64decode(payload_text))
        if not isinstance(header, dict) or header.get("alg") != "HS256":
            raise ValueError("Unsupported token algorithm.")
        if not isinstance(payload, dict) or payload.get("type") != expected_type:
            raise ValueError("Invalid token type.")
        expiry = payload.get("exp")
        subject = payload.get("sub")
        version = payload.get("ver")
        if (
            not isinstance(expiry, int)
            or isinstance(expiry, bool)
            or expiry <= int(time.time())
            or not isinstance(subject, str)
            or not subject.isdecimal()
            or not isinstance(version, int)
            or isinstance(version, bool)
            or version < 0
        ):
            raise ValueError("Invalid or expired token.")
        return payload
    except (KeyError, TypeError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("Invalid token.") from error
