"""Integration-wide actions."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

import probatio
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.service import async_register_admin_service

from .application.audit import audit
from .application.credentials import async_rotate_key
from .const import (
    CHANNEL_WAIT_DEFAULT_SECONDS,
    CHANNEL_WAIT_MAX_SECONDS,
    CHANNEL_WAIT_MIN_SECONDS,
    DOMAIN,
    FIRMWARE_WAIT_DEFAULT_SECONDS,
    FIRMWARE_WAIT_MAX_SECONDS,
    FIRMWARE_WAIT_MIN_SECONDS,
    REBOOT_WAIT_DEFAULT_SECONDS,
    REBOOT_WAIT_MAX_SECONDS,
    REBOOT_WAIT_MIN_SECONDS,
    SERVICE_CHECK_FIRMWARE,
    SERVICE_FIND_CHANNELS,
    SERVICE_REBOOT_NODE,
    SERVICE_REFRESH_NOW,
    SERVICE_ROTATE_KEY,
    SERVICE_UPDATE_FIRMWARE,
)
from .domain.errors import SecretUnavailableError

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall

    from .coordinator import LinksysConfigEntry, LinksysCoordinator

ATTR_DEVICE_ID = "device_id"
ATTR_WAIT = "wait_for_online"
ATTR_WAIT_CHANNELS = "wait_for_channels"
ATTR_TIMEOUT = "timeout"
_REBOOT_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_DEVICE_ID): probatio.All(cv.ensure_list, [cv.string]),
        probatio.Optional(ATTR_WAIT, default=False): cv.boolean,
        probatio.Optional(
            ATTR_TIMEOUT, default=REBOOT_WAIT_DEFAULT_SECONDS
        ): probatio.All(
            probatio.Coerce(int),
            probatio.Range(min=REBOOT_WAIT_MIN_SECONDS, max=REBOOT_WAIT_MAX_SECONDS),
        ),
    }
)
_CHECK_SCHEMA = probatio.Schema(
    {probatio.Required(ATTR_DEVICE_ID): probatio.All(cv.ensure_list, [cv.string])}
)
_UPDATE_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_DEVICE_ID): probatio.All(cv.ensure_list, [cv.string]),
        probatio.Optional(ATTR_WAIT, default=False): cv.boolean,
        probatio.Optional(
            ATTR_TIMEOUT, default=FIRMWARE_WAIT_DEFAULT_SECONDS
        ): probatio.All(
            probatio.Coerce(int),
            probatio.Range(
                min=FIRMWARE_WAIT_MIN_SECONDS, max=FIRMWARE_WAIT_MAX_SECONDS
            ),
        ),
    }
)
_CHANNELS_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_DEVICE_ID): probatio.All(cv.ensure_list, [cv.string]),
        probatio.Optional(ATTR_WAIT_CHANNELS, default=False): cv.boolean,
        probatio.Optional(
            ATTR_TIMEOUT, default=CHANNEL_WAIT_DEFAULT_SECONDS
        ): probatio.All(
            probatio.Coerce(int),
            probatio.Range(min=CHANNEL_WAIT_MIN_SECONDS, max=CHANNEL_WAIT_MAX_SECONDS),
        ),
    }
)


def _loaded_coordinators(hass: HomeAssistant) -> list[LinksysCoordinator]:
    entries: list[LinksysConfigEntry] = hass.config_entries.async_loaded_entries(DOMAIN)
    return [e.runtime_data for e in entries]


def _resolve_targets(call: ServiceCall) -> list[tuple[LinksysCoordinator, str]]:
    """Map the selected devices to their coordinator and node serial."""
    hass = call.hass
    registry = dr.async_get(hass)
    coordinators = _loaded_coordinators(hass)
    targets: list[tuple[LinksysCoordinator, str]] = []
    for device_id in call.data[ATTR_DEVICE_ID]:
        device = registry.async_get(device_id)
        serial = next(
            (i[1] for i in (device.identifiers if device else ()) if i[0] == DOMAIN),
            None,
        )
        coordinator = next(
            (c for c in coordinators if serial and serial in c.data.node_by_serial),
            None,
        )
        if serial is None or coordinator is None:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="unknown_node"
            )
        targets.append((coordinator, serial))
    return targets


async def _async_reboot_node(call: ServiceCall) -> None:
    targets = _resolve_targets(call)
    wait = call.data[ATTR_WAIT]
    timeout = call.data[ATTR_TIMEOUT] if wait else None
    # Reboot every node at once and wait for all of them together, so the
    # wait lasts as long as the slowest node and not the sum of them.
    results = await asyncio.gather(
        *(
            c.async_reboot_node(s, call.context, wait_timeout=timeout)
            for c, s in targets
        ),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, Exception):
            raise result


async def _async_update_firmware(call: ServiceCall) -> None:
    # The router updates the whole mesh, so each router is asked once even when
    # several of its nodes are selected.
    coordinators = {id(c): c for c, _ in _resolve_targets(call)}.values()
    timeout = call.data[ATTR_TIMEOUT] if call.data[ATTR_WAIT] else None
    results = await asyncio.gather(
        *(
            c.async_update_firmware(call.context, wait_timeout=timeout)
            for c in coordinators
        ),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, Exception):
            raise result


async def _async_check_firmware(call: ServiceCall) -> None:
    # The router checks the whole mesh at once: ask each router one time.
    coordinators = {id(c): c for c, _ in _resolve_targets(call)}.values()
    results = await asyncio.gather(
        *(c.async_check_firmware(call.context) for c in coordinators),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, Exception):
            raise result


async def _async_find_channels(call: ServiceCall) -> None:
    # The router chooses channels for the whole mesh: ask each router one time.
    coordinators = {id(c): c for c, _ in _resolve_targets(call)}.values()
    timeout = call.data[ATTR_TIMEOUT] if call.data[ATTR_WAIT_CHANNELS] else None
    results = await asyncio.gather(
        *(
            c.async_start_channel_scan(call.context, wait_timeout=timeout)
            for c in coordinators
        ),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, Exception):
            raise result


async def _async_refresh_now(call: ServiceCall) -> None:
    coordinators = _loaded_coordinators(call.hass)
    if not coordinators:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_hub")
    for coordinator in coordinators:
        await coordinator.async_request_refresh()


async def _async_rotate_key(call: ServiceCall) -> None:
    user_id = call.context.user_id
    try:
        await async_rotate_key(call.hass)
    except SecretUnavailableError as exc:
        audit("key_rotation", "failure", None, user_id)
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="secret_unavailable"
        ) from exc
    audit("key_rotation", "success", None, user_id)


def async_register_actions(hass: HomeAssistant) -> None:
    """Register every action, all administrator only."""
    async_register_admin_service(
        hass, DOMAIN, SERVICE_REBOOT_NODE, _async_reboot_node, _REBOOT_SCHEMA
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_UPDATE_FIRMWARE, _async_update_firmware, _UPDATE_SCHEMA
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_CHECK_FIRMWARE, _async_check_firmware, _CHECK_SCHEMA
    )
    async_register_admin_service(
        hass, DOMAIN, SERVICE_FIND_CHANNELS, _async_find_channels, _CHANNELS_SCHEMA
    )
    async_register_admin_service(hass, DOMAIN, SERVICE_REFRESH_NOW, _async_refresh_now)
    async_register_admin_service(hass, DOMAIN, SERVICE_ROTATE_KEY, _async_rotate_key)
