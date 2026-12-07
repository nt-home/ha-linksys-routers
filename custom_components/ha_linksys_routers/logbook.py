"""Describe mesh events for the Activity (logbook) card of each device."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.logbook import LOGBOOK_ENTRY_MESSAGE, LOGBOOK_ENTRY_NAME
from homeassistant.core import callback

from .application.events import EventType
from .const import DOMAIN, EVENT_BUS_NAME

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from homeassistant.core import Event, HomeAssistant

HUB_LABEL = "Linksys Routers"
MAX_TEXT = 64

# Fixed sentences; the device name comes first, so each reads "<name> <message>".
_MESSAGES: dict[str, str] = {
    EventType.WAN_CONNECTED: "internet connection restored",
    EventType.WAN_DISCONNECTED: "internet connection lost",
    EventType.WAN_IP_CHANGED: "WAN IP address changed",
    EventType.NODE_ONLINE: "came back online",
    EventType.NODE_OFFLINE: "went offline",
    EventType.NODE_REBOOTED: "restarted",
    EventType.NODE_REBOOT_REQUESTED: "restart requested",
    EventType.NODE_ADDED: "joined the mesh",
    EventType.NODE_REMOVED: "left the mesh",
    EventType.MODE_CHANGED: "operating mode changed to {detail}",
    EventType.AUTHENTICATION_FAILED: "sign-in to the router failed",
    EventType.FIRMWARE_UPDATE_AVAILABLE: "firmware {detail} available",
    EventType.NODE_FIRMWARE_UPDATED: "updated to firmware {detail}",
    EventType.NODE_BACKHAUL_CHANGED: "connection to the mesh changed{via}",
    EventType.CLIENT_JOINED: "{client} connected",
    EventType.CLIENT_LEFT: "{client} disconnected",
    EventType.CHANNEL_SCAN_STARTED: "channel scan started",
    EventType.CHANNEL_SCAN_COMPLETED: "channel scan completed",
    EventType.SPEED_TEST_STARTED: "speed check started",
    EventType.SPEED_TEST_COMPLETED: "speed check completed{result}",
    EventType.SPEED_TEST_FAILED: "speed check failed{detail_paren}",
}


def _clean(value: object) -> str:
    """Return untrusted router text as short printable text."""
    text = "".join(ch for ch in str(value) if ch.isprintable()).strip()
    return text[:MAX_TEXT]


def _speed_result(data: Mapping[str, Any]) -> str:
    parts = []
    for key, unit in (
        ("download_mbps", "Mbit/s down"),
        ("upload_mbps", "Mbit/s up"),
        ("latency_ms", "ms latency"),
    ):
        value = data.get(key)
        if isinstance(value, int | float):
            parts.append(f"{value:g} {unit}")
    return f": {', '.join(parts)}" if parts else ""


def describe(data: Mapping[str, Any]) -> dict[str, str]:
    """Return the logbook name and message for one integration event."""
    kind = _clean(data.get("type", ""))
    name = _clean(data.get("node_name") or "") or _clean(data.get("node_serial") or "")
    template = _MESSAGES.get(kind)
    if template is None:
        return {LOGBOOK_ENTRY_NAME: name or HUB_LABEL, LOGBOOK_ENTRY_MESSAGE: kind}
    detail = _clean(data.get("detail") or "")
    parent = _clean(data.get("parent_name") or "")
    message = template.format(
        detail=detail,
        client=_clean(data.get("client_name") or "") or "A client",
        via=f" (now through {parent})" if parent else "",
        result=_speed_result(data),
        detail_paren=f" ({detail})" if detail else "",
    )
    return {
        LOGBOOK_ENTRY_NAME: name or HUB_LABEL,
        LOGBOOK_ENTRY_MESSAGE: message,
    }


@callback
def async_describe_events(
    hass: HomeAssistant,
    async_describe_event: Callable[[str, str, Callable[[Event], dict[str, str]]], None],
) -> None:
    """Teach the logbook how to show the bus events of this integration."""

    @callback
    def _describe(event: Event) -> dict[str, str]:
        return describe(event.data)

    async_describe_event(DOMAIN, EVENT_BUS_NAME, _describe)
