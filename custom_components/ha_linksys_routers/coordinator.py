"""Data update coordinator publishing one immutable snapshot per refresh."""

from __future__ import annotations

import asyncio
import logging
import random
import time
from dataclasses import replace
from datetime import timedelta
from functools import partial
from typing import TYPE_CHECKING, Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryAuthFailed, HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .application.audit import audit
from .application.events import (
    ABSENT_REMOVE_SECONDS,
    NODE_SCOPED_EVENT_TYPES,
    EventDetector,
    EventType,
    LinksysEvent,
    stable_online_since,
)
from .application.issues import sync_certificate_changed_issue
from .application.reboot import RebootWatch
from .const import (
    ACTIVE_GRACE_SECONDS,
    ACTIVE_POLL_SECONDS,
    ACTIVE_TOLERANCE_SECONDS,
    DEFAULT_FAST_INTERVAL,
    DEFAULT_SLOW_INTERVAL,
    DOMAIN,
    EVENT_BUS_NAME,
    FIRMWARE_CHECK_WAIT_SECONDS,
    FIRMWARE_WAIT_DEFAULT_SECONDS,
    ISSUE_ACCOUNT_LOCKED,
    MANUFACTURER,
    MAX_BACKOFF_SECONDS,
    OPT_ALLOW_FIRMWARE_INSTALL,
    OPT_AREAS,
    OPT_CLIENT_EVENTS,
    OPT_FAST_INTERVAL,
    OPT_INCLUDED_CHILDREN,
    OPT_SLOW_INTERVAL,
    REBOOT_COOLDOWN_SECONDS,
    REBOOT_OFFLINE_GRACE_SECONDS,
    SETTING_DFS,
    SETTING_UPNP,
)
from .domain.catalog import full_name
from .domain.errors import (
    AccountLockedError,
    CannotConnectError,
    CertificateMismatchError,
    HostNotFoundError,
    InvalidAuthError,
    LinksysError,
    NotPrimaryNodeError,
    OperationInProgressError,
    UnknownActionError,
)
from .domain.models import (
    HubIdentity,
    HubSnapshot,
    NetworkMode,
    Node,
    NodeRole,
    SlowSnapshot,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from homeassistant.core import Context, HomeAssistant

    from .domain.ports import HubPort

_LOGGER = logging.getLogger(__name__)

_ROLE_LABEL = {NodeRole.PRIMARY: "primary node", NodeRole.CHILD: "child node"}

type LinksysConfigEntry = ConfigEntry[LinksysCoordinator]


def failure_translation(exc: LinksysError) -> dict[str, Any]:
    """Return the translated message arguments for a failed connection.

    The cause travels in the message, which Home Assistant logs once when the
    hub is lost, so a proxy answer, a TLS failure and a DNS failure can be
    told apart instead of all reading "could not reach the router".
    """
    return {
        "translation_domain": DOMAIN,
        "translation_key": (
            "cannot_resolve" if isinstance(exc, HostNotFoundError) else "cannot_connect"
        ),
        "translation_placeholders": {"reason": str(exc) or type(exc).__name__},
    }


def _user_of(context: Context | None) -> str | None:
    """Return the Home Assistant user id behind a call, if any."""
    return context.user_id if context else None


class LinksysCoordinator(DataUpdateCoordinator[HubSnapshot]):
    """Refresh the hub on a fast cadence, with slow data on its own cadence."""

    config_entry: LinksysConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: LinksysConfigEntry,
        client: HubPort,
        identity: HubIdentity,
    ) -> None:
        """Create the coordinator."""
        self._fast = int(entry.options.get(OPT_FAST_INTERVAL, DEFAULT_FAST_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{identity.serial}",
            update_interval=timedelta(seconds=self._fast),
        )
        self.client = client
        self.identity = identity
        self._slow_seconds = (
            int(entry.options.get(OPT_SLOW_INTERVAL, DEFAULT_SLOW_INTERVAL)) * 60
        )
        self._slow: SlowSnapshot | None = None
        self._slow_at: float | None = None
        self.all_nodes: tuple[Node, ...] = ()
        self._failures = 0
        self._detector = EventDetector(
            track_clients=bool(entry.options.get(OPT_CLIENT_EVENTS, False)),
            absent_seconds=ABSENT_REMOVE_SECONDS,
        )
        self._event_listeners: list[Callable[[LinksysEvent], None]] = []
        self._reboot_at: dict[str, float] = {}
        self._mode_reload = False
        self._active_until = 0.0
        self._waiting = 0
        self._tolerate_until = 0.0
        self._firmware_until = 0.0
        self._check_until = 0.0

    @callback
    def async_subscribe_events(
        self, listener: Callable[[LinksysEvent], None]
    ) -> Callable[[], None]:
        """Register an event listener and return its unsubscribe function."""
        self._event_listeners.append(listener)

        def _remove() -> None:
            if listener in self._event_listeners:
                self._event_listeners.remove(listener)

        return _remove

    async def _async_update_data(self) -> HubSnapshot:
        try:
            fast = await self.client.async_fetch_fast(self.identity)
            if self._failures:
                # The hub was away (a restart, for one): read its uptime now,
                # so a restart is reported when the hub returns and not up to
                # a slow interval later.
                self._slow_at = None
            slow = await self._async_slow()
        except InvalidAuthError as exc:
            audit("authentication", "failure", self.config_entry.entry_id)
            self._fire(LinksysEvent(EventType.AUTHENTICATION_FAILED))
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from exc
        except AccountLockedError as exc:
            audit("authentication", "locked", self.config_entry.entry_id)
            self._fire(LinksysEvent(EventType.AUTHENTICATION_FAILED))
            ir.async_create_issue(
                self.hass,
                DOMAIN,
                f"{ISSUE_ACCOUNT_LOCKED}_{self.identity.serial}",
                is_fixable=False,
                # Linked to the entry, so removing the hub removes the issue.
                config_entry_id=self.config_entry.entry_id,
                severity=ir.IssueSeverity.ERROR,
                translation_key=ISSUE_ACCOUNT_LOCKED,
            )
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="account_locked"
            ) from exc
        except CertificateMismatchError as exc:
            audit("certificate", "mismatch", self.config_entry.entry_id)
            sync_certificate_changed_issue(self.hass, self.config_entry, raised=True)
            self._register_failure()
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="certificate_changed"
            ) from exc
        except NotPrimaryNodeError as exc:
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="not_primary_node"
            ) from exc
        except CannotConnectError as exc:
            if self.data is not None and time.monotonic() < self._tolerate_until:
                # A busy hub may not answer during a speed check or scan: keep
                # the last data and look again soon instead of going unavailable.
                _LOGGER.debug("Hub did not answer during a scan or speed check")
                self.update_interval = timedelta(
                    seconds=min(self._fast, ACTIVE_POLL_SECONDS)
                )
                return self.data
            self._register_failure()
            raise UpdateFailed(**failure_translation(exc)) from exc
        except LinksysError as exc:
            self._register_failure()
            raise UpdateFailed(**failure_translation(exc)) from exc
        ir.async_delete_issue(
            self.hass, DOMAIN, f"{ISSUE_ACCOUNT_LOCKED}_{self.identity.serial}"
        )
        sync_certificate_changed_issue(self.hass, self.config_entry, raised=False)
        self.all_nodes = fast.nodes
        clients = fast.clients
        if fast.wan.mode is NetworkMode.UNKNOWN and self.data is not None:
            # No client list is read when the mode is unknown: keep the last one
            # instead of reporting every tracked client as away.
            clients = self.data.clients
        snapshot = HubSnapshot(
            identity=self.identity,
            wan=fast.wan,
            nodes=self._filter_nodes(fast.nodes),
            clients=clients,
            firmware=slow.firmware,
            stats=slow.stats,
            channel_scan_running=fast.channel_scan_running,
            speed_test=fast.speed_test,
            ports=fast.ports,
            settings=slow.settings,
        )
        excluded = {n.serial for n in fast.nodes} - {n.serial for n in snapshot.nodes}
        # Publish first so automations that react to an event read the new data.
        self.data = snapshot
        self._publish(snapshot, excluded)
        self._register_success(snapshot)
        return snapshot

    async def _async_slow(self) -> SlowSnapshot:
        now = time.monotonic()
        if (
            self._slow is None
            or self._slow_at is None
            or now < self._firmware_until
            or now < self._check_until
            or now - self._slow_at >= self._slow_seconds
        ):
            fresh = await self.client.async_fetch_slow(self.identity)
            if self._slow is not None:
                kept = stable_online_since(
                    self._slow.stats.online_since, fresh.stats.online_since
                )
                if kept != fresh.stats.online_since:
                    fresh = replace(
                        fresh, stats=replace(fresh.stats, online_since=kept)
                    )
            self._slow = fresh
            self._slow_at = now
        return self._slow

    def _filter_nodes(self, nodes: tuple[Node, ...]) -> tuple[Node, ...]:
        included = self.config_entry.options.get(OPT_INCLUDED_CHILDREN)
        if included is None:
            return nodes
        allowed = set(included)
        return tuple(
            n for n in nodes if n.role is NodeRole.PRIMARY or n.serial in allowed
        )

    def _register_success(self, snapshot: HubSnapshot) -> None:
        if self._failures >= 3:  # noqa: PLR2004
            _LOGGER.info("Connection to the hub recovered")
        self._failures = 0
        # Poll quickly while a scan or speed check runs so its end is seen soon.
        speed = snapshot.speed_test
        busy = bool(snapshot.channel_scan_running) or bool(speed and speed.running)
        if now_installing := time.monotonic() < self._firmware_until:
            if not self._firmware_in_flight(snapshot):
                self._firmware_until = 0.0
                now_installing = False
            busy = busy or now_installing
        if busy:
            self._tolerate_until = time.monotonic() + ACTIVE_TOLERANCE_SECONDS
        if busy or time.monotonic() < self._active_until:
            self.update_interval = timedelta(
                seconds=min(self._fast, ACTIVE_POLL_SECONDS)
            )
        else:
            self.update_interval = timedelta(seconds=self._fast)

    @staticmethod
    def _firmware_in_flight(snapshot: HubSnapshot) -> bool:
        """Return True while an update is available or being installed."""
        return any(
            s.update_pending or s.available_version is not None
            for s in snapshot.firmware.values()
        ) or not all(n.online for n in snapshot.nodes)

    def _register_failure(self) -> None:
        self._failures += 1
        if self._failures == 3:  # noqa: PLR2004
            _LOGGER.warning("The hub has not answered for 3 consecutive refreshes")
        if time.monotonic() < self._active_until:
            # A node that was told to reboot is expected to be away: keep
            # asking quickly so its return is seen without back-off delay.
            self.update_interval = timedelta(
                seconds=min(self._fast, ACTIVE_POLL_SECONDS)
            )
            return
        backoff = min(self._fast * 2**self._failures, MAX_BACKOFF_SECONDS)
        jitter = random.uniform(0, backoff * 0.1)  # noqa: S311
        self.update_interval = timedelta(seconds=max(self._fast, backoff + jitter))

    def _publish(self, snapshot: HubSnapshot, excluded: set[str]) -> None:
        events, removed = self._detector.update(snapshot)
        # Nodes the user switched off in the options leave Home Assistant too.
        self._sync_devices(snapshot, [*removed, *sorted(excluded)])
        for event in events:
            self._fire(event)
            if event.type is EventType.MODE_CHANGED and not self._mode_reload:
                self._mode_reload = True
                self.hass.config_entries.async_schedule_reload(
                    self.config_entry.entry_id
                )

    def _sync_devices(self, snapshot: HubSnapshot, removed: list[str]) -> None:
        registry = dr.async_get(self.hass)
        entry_id = self.config_entry.entry_id
        areas: dict[str, str] = self.config_entry.options.get(OPT_AREAS, {})
        hub_id: str | None = None
        ordered = sorted(snapshot.nodes, key=lambda n: n.role is not NodeRole.PRIMARY)
        for node in ordered:
            identifiers = {(DOMAIN, node.serial)}
            existing = registry.async_get_device_by_identifier(
                next(iter(identifiers)), entry_id
            )
            device = registry.async_get_or_create(
                config_entry_id=entry_id,
                identifiers=identifiers,
                connections={("mac", node.mac)} if node.mac else None,
                manufacturer=MANUFACTURER,
                model=f"{full_name(node.model)} ({_ROLE_LABEL[node.role]})",
                name=node.name,
                serial_number=node.serial,
                sw_version=node.firmware,
                hw_version=node.hardware,
                via_device_id=None if node.role is NodeRole.PRIMARY else hub_id,
            )
            if node.role is NodeRole.PRIMARY:
                hub_id = device.id
            if existing is None and (area := areas.get(node.serial)):
                registry.async_update_device(device.id, area_id=area)
        for serial in removed:
            stale = registry.async_get_device_by_identifier((DOMAIN, serial), entry_id)
            if stale is not None:
                registry.async_update_device(stale.id, remove_config_entry_id=entry_id)

    def _fire(self, event: LinksysEvent, context: Context | None = None) -> None:
        payload: dict[str, float | int | str] = {"type": event.type.value}
        if event.node_name:
            payload["node_name"] = event.node_name
        if event.node_serial:
            payload["node_serial"] = event.node_serial
        if event.detail:
            payload["detail"] = event.detail
        if event.client_name:
            payload["client_name"] = event.client_name
        if event.client_mac:
            payload["client_mac"] = event.client_mac
        if event.data:
            payload.update(event.data)
        if device_id := self._device_id_for(event):
            payload["device_id"] = device_id
        self.hass.bus.async_fire(EVENT_BUS_NAME, payload, context=context)
        for listener in list(self._event_listeners):
            listener(event)

    def _device_id_for(self, event: LinksysEvent) -> str | None:
        """Return the device an event belongs to: its node, else the hub.

        This is what puts an entry on the right device's Activity card.
        """
        registry = dr.async_get(self.hass)
        serials = [self.identity.serial]
        if event.type in NODE_SCOPED_EVENT_TYPES and event.node_serial:
            serials.insert(0, event.node_serial)
        for serial in serials:
            device = registry.async_get_device_by_identifier(
                (DOMAIN, serial), self.config_entry.entry_id
            )
            if device is not None:
                return device.id
        return None

    async def async_reboot_node(
        self,
        serial: str,
        context: Context | None = None,
        *,
        wait_timeout: float | None = None,
    ) -> None:
        """Reboot one node, refusing repeats inside the cooldown window.

        With ``wait_timeout`` the call returns only once the node is back online.
        """
        node = self.data.node_by_serial.get(serial)
        if node is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="unknown_node"
            )
        now = time.monotonic()
        last = self._reboot_at.get(serial)
        if last is not None and now - last < REBOOT_COOLDOWN_SECONDS:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="reboot_recent"
            )
        self._reboot_at[serial] = now
        entry_id = self.config_entry.entry_id
        user_id = _user_of(context)
        try:
            await self.client.async_reboot(node)
        except InvalidAuthError as exc:
            audit("reboot", "failure", entry_id, user_id)
            self._reboot_at.pop(serial, None)
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from exc
        except LinksysError as exc:
            audit("reboot", "failure", entry_id, user_id)
            self._reboot_at.pop(serial, None)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="reboot_failed"
            ) from exc
        audit("reboot", "success", entry_id, user_id)
        _LOGGER.info("Reboot requested for %s", node.name)
        self._fire(
            LinksysEvent(EventType.NODE_REBOOT_REQUESTED, node.name, node.serial),
            context,
        )
        if wait_timeout is not None:
            await self._async_wait_online(node.serial, wait_timeout)

    def node_reachable(self, serial: str) -> bool:
        """Return True when the node answers: the hub is reachable and lists it online.

        The hub itself is reachable exactly when a refresh succeeds.
        """
        node = self.data.node_by_serial.get(serial)
        return self.last_update_success and node is not None and node.online

    async def _async_wait_online(self, serial: str, limit: float) -> None:
        """Wait for a rebooted node to go offline and return, or give up."""
        started = time.monotonic()
        watch = RebootWatch(started, REBOOT_OFFLINE_GRACE_SECONDS)
        back: asyncio.Future[None] = self.hass.loop.create_future()

        @callback
        def _check() -> None:
            online = self.node_reachable(serial)
            if watch.observe(online, time.monotonic()) and not back.done():
                back.set_result(None)

        # Poll quickly for the whole wait, and do not back off while it is away.
        self._waiting += 1
        self._active_until = max(self._active_until, started + limit)
        self.update_interval = timedelta(seconds=min(self._fast, ACTIVE_POLL_SECONDS))
        unsubscribe = self.async_add_listener(_check)
        try:
            await asyncio.wait_for(back, limit)
        except TimeoutError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="reboot_wait_timeout",
                translation_placeholders={"seconds": str(int(limit))},
            ) from exc
        finally:
            unsubscribe()
            self._waiting -= 1
            if not self._waiting:
                self._active_until = 0.0

    async def async_start_channel_scan(self, context: Context | None = None) -> None:
        """Start Channel Finder unless the hub is already scanning."""
        if self.data.channel_scan_running is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_supported"
            )
        if self.data.channel_scan_running:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="channel_scan_running"
            )
        await self._async_start(
            "channel_scan", self.client.async_start_channel_scan, context
        )

    async def async_start_speed_test(self, context: Context | None = None) -> None:
        """Start a manual speed check unless one is already running."""
        state = self.data.speed_test
        if state is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_supported"
            )
        if state.running:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="speed_test_running"
            )
        await self._async_start(
            "speed_test", self.client.async_start_speed_test, context
        )

    async def async_update_firmware(
        self,
        context: Context | None = None,
        *,
        wait_timeout: float | None = None,
    ) -> None:
        """Install the firmware updates the router offers, on every node.

        The router updates the whole mesh at once. With ``wait_timeout`` the
        call returns only once every node is up to date and back online.
        """
        if not self.config_entry.options.get(OPT_ALLOW_FIRMWARE_INSTALL, False):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="firmware_install_disabled"
            )
        status = self.data.firmware
        if any(s.update_pending for s in status.values()):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="firmware_update_running"
            )
        if not any(s.available_version for s in status.values()):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="no_firmware_update"
            )
        limit = wait_timeout or FIRMWARE_WAIT_DEFAULT_SECONDS
        await self._async_start(
            "firmware_update",
            self.client.async_update_firmware,
            context,
            busy_key="firmware_update_running",
        )
        _LOGGER.info("Firmware update requested")
        self._firmware_until = time.monotonic() + limit
        self._slow_at = None
        self._fire(LinksysEvent(EventType.FIRMWARE_UPDATE_REQUESTED), context)
        if wait_timeout is not None:
            await self._async_wait_firmware(wait_timeout)

    async def async_check_firmware(self, context: Context | None = None) -> None:
        """Ask the router to look for new firmware, without installing it.

        The result shows in the firmware entities and as a
        ``firmware_check_completed`` event once the router reports it.
        """
        if any(s.update_pending for s in self.data.firmware.values()):
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="firmware_update_running"
            )
        self._slow_at = None  # the refresh after the request reads the new stamp
        await self._async_start(
            "firmware_check",
            self.client.async_check_firmware,
            context,
            busy_key="firmware_update_running",
            requested=LinksysEvent(EventType.FIRMWARE_CHECK_REQUESTED),
            refresh_now=True,
        )
        _LOGGER.info("Firmware check requested")
        # Read the router's answer on every quick refresh for a short while.
        now = time.monotonic()
        self._check_until = now + FIRMWARE_CHECK_WAIT_SECONDS
        self._active_until = max(self._active_until, self._check_until)

    async def async_set_setting(
        self, setting: str, enabled: bool, context: Context | None = None
    ) -> None:
        """Switch UPnP or DFS on the router, when the router reports it."""
        settings = self.data.settings
        if setting == SETTING_UPNP:
            start = partial(self.client.async_set_upnp, enabled)
            known = settings is not None and settings.upnp_enabled is not None
        elif setting == SETTING_DFS:
            start = partial(self.client.async_set_dfs, enabled)
            known = settings is not None and settings.dfs_enabled is not None
        else:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_supported"
            )
        if not known:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_supported"
            )
        self._slow_at = None  # the refresh after the write re-reads the settings
        await self._async_start(
            f"set_{setting}",
            start,
            context,
            requested=LinksysEvent(
                EventType.SETTING_CHANGE_REQUESTED,
                detail="enabled" if enabled else "disabled",
                data={"setting": setting},
            ),
            refresh_now=True,
        )

    async def _async_wait_firmware(self, limit: float) -> None:
        """Wait until no update is pending or available and every node is back."""
        done: asyncio.Future[None] = self.hass.loop.create_future()

        @callback
        def _check() -> None:
            if (
                self.last_update_success
                and not self._firmware_in_flight(self.data)
                and not done.done()
            ):
                done.set_result(None)

        unsubscribe = self.async_add_listener(_check)
        try:
            await asyncio.wait_for(done, limit)
        except TimeoutError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="firmware_wait_timeout",
                translation_placeholders={"seconds": str(int(limit))},
            ) from exc
        finally:
            unsubscribe()

    async def _async_start(
        self,
        name: str,
        start: Callable[[], Awaitable[None]],
        context: Context | None,
        *,
        busy_key: str = "channel_scan_running",
        requested: LinksysEvent | None = None,
        refresh_now: bool = False,
    ) -> None:
        entry_id = self.config_entry.entry_id
        user_id = _user_of(context)
        try:
            await start()
        except InvalidAuthError as exc:
            audit(name, "failure", entry_id, user_id)
            self.config_entry.async_start_reauth(self.hass)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from exc
        except OperationInProgressError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key=busy_key
            ) from exc
        except UnknownActionError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_supported"
            ) from exc
        except LinksysError as exc:
            audit(name, "failure", entry_id, user_id)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="start_failed"
            ) from exc
        audit(name, "success", entry_id, user_id)
        if requested is not None:
            # Before the refresh below, so the request reads before its effect.
            self._fire(requested, context)
        # The hub may take a moment to report the run: keep polling briefly.
        self._active_until = time.monotonic() + ACTIVE_GRACE_SECONDS
        self._tolerate_until = time.monotonic() + ACTIVE_TOLERANCE_SECONDS
        self.update_interval = timedelta(seconds=min(self._fast, ACTIVE_POLL_SECONDS))
        if refresh_now:
            # A switch must show the new value at once, not after the debounce.
            await self.async_refresh()
        else:
            await self.async_request_refresh()
