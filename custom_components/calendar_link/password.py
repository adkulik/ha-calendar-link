"""Passwords of links. Only a hash is kept."""

import asyncio
import base64
import binascii
import hashlib
import hmac
import secrets
from collections import deque

MIN_LENGTH = 8

# After this many wrong passwords in this many seconds, a link takes none for a while.
MAX_WRONG = 20
WINDOW = 900.0


def hash_password(password: str) -> str:
    """Return the text to keep. Slow on purpose: call it in the executor."""
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}:{_scrypt(password, salt).hex()}"


def check_password(password: str, kept: str) -> bool:
    """Return whether the password is right. Slow on purpose: call it in the executor."""
    salt, _, expected = kept.partition(":")
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)), bytes.fromhex(expected))


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8", "replace"), salt=salt, n=2**14, r=8, p=1, dklen=32)


def read_basic(header: str | None) -> str | None:
    """Return the password of an Authorization header. The user name does not matter."""
    kind, _, value = (header or "").partition(" ")
    if kind.lower() != "basic":
        return None
    try:
        raw = base64.b64decode(value.strip(), validate=True)
    except binascii.Error, ValueError:
        return None
    try:
        text = raw.decode()
    except UnicodeDecodeError:
        text = raw.decode("latin-1")
    _, colon, password = text.partition(":")
    return password if colon else None


class Throttle:
    """Counts the wrong passwords of a link."""

    def __init__(self) -> None:
        """Start with none."""
        # Held while a password is checked: otherwise many sent at once would all be let through before the first counts.
        self.lock = asyncio.Lock()
        self._wrong: deque[float] = deque(maxlen=MAX_WRONG)

    def blocked(self, now: float) -> bool:
        """Return whether there were too many lately."""
        return len(self._wrong) == MAX_WRONG and now - self._wrong[0] < WINDOW

    def add_wrong(self, now: float) -> None:
        """Count one more."""
        self._wrong.append(now)
