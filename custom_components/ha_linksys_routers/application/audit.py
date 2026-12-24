"""Audit records for security relevant events (no secrets, no addresses)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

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


async def async_audit_refusal(
    hass: HomeAssistant, user_id: str | None, entry_id: str | None = None
) -> bool:
    """Return True, and write an audit record, when the caller is no administrator.

    A call without a user comes from an automation or a script and is allowed.
    """
    if user_id is None:
        return False
    user = await hass.auth.async_get_user(user_id)
    if user is not None and user.is_admin:
        return False
    audit("access", "denied", entry_id, user_id)
    return True
