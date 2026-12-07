"""Audit records for security relevant events (no secrets, no addresses)."""

from __future__ import annotations

import logging

AUDIT_LOGGER = logging.getLogger("custom_components.ha_linksys_routers.audit")


def audit(
    event: str,
    outcome: str,
    entry_id: str | None = None,
    user_id: str | None = None,
) -> None:
    """Write one audit record: event, outcome, entry id and the acting user id.

    The user is the Home Assistant user id (never a name or address); it is left
    out when the action did not come from a signed-in user.
    """
    suffix = f" user={user_id}" if user_id else ""
    AUDIT_LOGGER.info(
        "audit event=%s outcome=%s entry=%s%s", event, outcome, entry_id or "-", suffix
    )
