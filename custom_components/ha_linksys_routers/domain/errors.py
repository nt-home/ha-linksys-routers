"""Domain errors raised across layer boundaries."""

from __future__ import annotations


class LinksysError(Exception):
    """Base class for every error raised by this integration."""


class CannotConnectError(LinksysError):
    """The hub could not be reached or answered with unusable data."""


class ConnectionTimeoutError(CannotConnectError):
    """The hub did not answer within the allowed time."""


class HostNotFoundError(CannotConnectError):
    """The host name could not be resolved (Home Assistant's DNS failed)."""


class UnsupportedDeviceError(LinksysError):
    """The endpoint is reachable but does not speak JNAP."""


class InvalidAuthError(LinksysError):
    """The hub rejected the admin credentials."""


class AccountLockedError(LinksysError):
    """The hub locked or delayed admin authentication attempts."""


class JnapResultError(LinksysError):
    """The hub returned a non-OK JNAP result for an action."""

    def __init__(self, result: str) -> None:
        """Store the JNAP result code."""
        super().__init__(result)
        self.result = result


class UnknownActionError(JnapResultError):
    """The firmware does not implement the requested JNAP action."""


class NotPrimaryNodeError(LinksysError):
    """The endpoint is a child node, not the primary node."""


class InvalidHostError(LinksysError):
    """The supplied host is not an acceptable hub address."""


class SecretUnavailableError(LinksysError):
    """The stored admin password cannot be decrypted (missing or wrong key)."""


class OperationInProgressError(JnapResultError):
    """The hub is already running the requested operation."""


class CertificateMismatchError(LinksysError):
    """The router presented a certificate other than the pinned one."""
