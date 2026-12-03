"""Authenticated encryption of the stored admin password."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from ..domain.errors import SecretUnavailableError

if TYPE_CHECKING:
    from collections.abc import Sequence

PREFIX = "enc:v1:"


def generate_key() -> str:
    """Return a new random key (URL-safe base64, 256 bits)."""
    return Fernet.generate_key().decode()


def is_encrypted(value: str) -> bool:
    """Return True when the value is a token produced by :class:`PasswordCipher`."""
    return value.startswith(PREFIX)


class PasswordCipher:
    """Encrypt and decrypt secrets with Fernet (AES-128-CBC + HMAC-SHA256).

    Several keys may be given, newest first: new tokens use the first key and
    every key can open a token, which is what makes a key rotation possible.
    """

    def __init__(self, keys: str | Sequence[str]) -> None:
        """Create a cipher; raises SecretUnavailableError for a malformed key."""
        listed = [keys] if isinstance(keys, str) else list(keys)
        try:
            self._fernet = MultiFernet([Fernet(key.encode()) for key in listed])
        except ValueError as exc:  # also an empty list
            raise SecretUnavailableError from exc

    def __repr__(self) -> str:
        """Return a representation that excludes the keys."""
        return "PasswordCipher()"

    def encrypt(self, plaintext: str) -> str:
        """Return the tagged ciphertext of ``plaintext``."""
        return PREFIX + self._fernet.encrypt(plaintext.encode()).decode()

    def decrypt(self, token: str) -> str:
        """Return the plaintext, raising SecretUnavailableError on any failure."""
        if not is_encrypted(token):
            raise SecretUnavailableError
        try:
            return self._fernet.decrypt(token.removeprefix(PREFIX).encode()).decode()
        except (InvalidToken, ValueError) as exc:
            raise SecretUnavailableError from exc

    def rotate(self, token: str) -> str:
        """Re-encrypt a tagged token under the newest key."""
        if not is_encrypted(token):
            raise SecretUnavailableError
        try:
            fresh = self._fernet.rotate(token.removeprefix(PREFIX).encode())
        except (InvalidToken, ValueError) as exc:
            raise SecretUnavailableError from exc
        return PREFIX + fresh.decode()
