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
from homeassistant.helpers.event import async_call_later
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
    MAX_NODES,
    OPT_ALLOW_FIRMWARE_INSTALL,
    OPT_AREAS,
    OPT_CLIENT_EVENTS,
    OPT_FAST_INTERVAL,
    OPT_INCLUDED_CHILDREN,
    OPT_SLOW_INTERVAL,
    REBOOT_COOLDOWN_SECONDS,
    REBOOT_OFFLINE_GRACE_SECONDS,
    REBOOT_WAIT_DEFAULT_SECONDS,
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
    FastSnapshot,
    HubIdentity,
    HubSnapshot,
    NetworkMode,
    Node,
    NodeRole,
    SlowSnapshot,
)

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable
    from datetime import datetime

    from homeassistant.core import Context, HomeAssistant

    from .domain.ports import HubPort

_LOGGER = logging.getLogger(__name__)

_ROLE_LABEL = {NodeRole.PRIMARY: "primary node", NodeRole.CHILD: "child node"}

# Registry fields of a node; the device registry is only rewritten when they change.
type _DeviceKey = tuple[
    tuple[tuple[str, str | None, str, NodeRole, str, str | None, str | None], ...],
    tuple[str, ...],
]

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
            # Not the serial: Home Assistant writes this name into its log lines.
            name=DOMAIN,
            update_interval=timedelta(seconds=self._fast),
            # Listeners run only when the snapshot changed (compared by value).
            always_update=False,
        )
        self.client = client
        self.identity = identity
        self._slow_seconds = (
            int(entry.options.get(OPT_SLOW_INTERVAL, DEFAULT_SLOW_INTERVAL)) * 60
        )
        self._slow: SlowSnapshot | None = None
        self._slow_at: float | None = None
        # Raised by every confirmed setting write: a slow read that started
        # before it carries the old value and must not be cached.
        self._slow_generation = 0
        self.all_nodes: tuple[Node, ...] = ()
        self._failures = 0
        self._detector = EventDetector(
            track_clients=bool(entry.options.get(OPT_CLIENT_EVENTS, False)),
            absent_seconds=ABSENT_REMOVE_SECONDS,
        )
        self._event_listeners: list[Callable[[LinksysEvent], None]] = []
        # Events found by a refresh, fired once it finished (entities available).
        self._pending_events: list[LinksysEvent] = []
        self._device_key: _DeviceKey | None = None
        # Serials of other hubs that this router claims, with the entry they belong to.
        self.foreign_serials: dict[str, str] = {}
        self._reboot_at: dict[str, float] = {}
        self._mode_reload = False
        self._active_until = 0.0
        self._waiting = 0
        # Every pending wait, so an unload ends them at once instead of at timeout.
        self._waiters: set[asyncio.Future[None]] = set()
        self._tolerate_until = 0.0
        self._firmware_until = 0.0
        self._check_until = 0.0
        entry.async_on_unload(self._async_end_waits)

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
                self._locked_issue_id,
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
        ir.async_delete_issue(self.hass, DOMAIN, self._locked_issue_id)
        # Issues of earlier versions were keyed by the serial: clear those too.
        ir.async_delete_issue(
            self.hass, DOMAIN, f"{ISSUE_ACCOUNT_LOCKED}_{self.identity.serial}"
        )
        sync_certificate_changed_issue(self.hass, self.config_entry, raised=False)
        reported = {n.serial for n in fast.nodes}
        fast = replace(fast, nodes=self._own_nodes(fast.nodes))
        self.all_nodes = fast.nodes
        clients = fast.clients
        if fast.wan.mode is NetworkMode.UNKNOWN and self.data is not None:
            # No client list is read when the mode is unknown: keep the last one
            # instead of reporting every tracked client as away.
            clients = self.data.clients
        snapshot = HubSnapshot(
            identity=self.identity,
            wan=fast.wan,
            nodes=self._filter_nodes(self._with_known_channels(fast)),
            clients=clients,
            firmware=slow.firmware or {},
            stats=slow.stats,
            channel_scan_running=fast.channel_scan_running,
            speed_test=fast.speed_test,
            ports=fast.ports,
            settings=slow.settings,
        )
        excluded = reported - {n.serial for n in snapshot.nodes}
        # Publish first so automations that react to an event read the new data.
        self.data = snapshot
        self._publish(snapshot, excluded)
        self._register_success(snapshot)
        return snapshot

    @property
    def _locked_issue_id(self) -> str:
        """Return the account-locked issue id, keyed by entry like other issues."""
        return f"{ISSUE_ACCOUNT_LOCKED}_{self.config_entry.entry_id}"

    async def _async_slow(self) -> SlowSnapshot:
        now = time.monotonic()
        if (
            self._slow is None
            or self._slow_at is None
            or now < self._firmware_until
            or now < self._check_until
            or now - self._slow_at >= self._slow_seconds
        ):
            generation = self._slow_generation
            fresh = await self.client.async_fetch_slow(self.identity)
            if generation != self._slow_generation:
                # A setting was written while this read was in flight: its
                # answer may predate the write. Keep what the read after the
                # write stored, and read again on the next refresh otherwise.
                return self._slow or fresh
            if self._slow is not None:
                kept = stable_online_since(
                    self._slow.stats.online_since, fresh.stats.online_since
                )
                if kept != fresh.stats.online_since:
                    fresh = replace(
                        fresh, stats=replace(fresh.stats, online_since=kept)
                    )
                if fresh.firmware is None:
                    # A refused read says nothing about the firmware: an empty
                    # status would read as "up to date" and "install finished".
                    fresh = replace(fresh, firmware=self._slow.firmware)
            self._slow = fresh
            self._slow_at = now
        return self._slow

    def _with_known_channels(self, fast: FastSnapshot) -> tuple[Node, ...]:
        """Keep the last channels of a node while a scan hides them.

        During a scan the router may leave out channels it is still choosing.
        """
        if not fast.channel_scan_running or self.data is None:
            return fast.nodes
        known = self.data.node_by_serial
        return tuple(
            replace(
                n,
                channels=known[n.serial].channels,
                heard_channels=known[n.serial].heard_channels,
            )
            if not n.channels and n.serial in known
            else n
            for n in fast.nodes
        )

    def _own_nodes(self, nodes: tuple[Node, ...]) -> tuple[Node, ...]:
        """Leave out nodes that claim the serial number of another configured hub.

        Entity ids follow the serial number, so a router that claims another
        hub's serial could take over its entities and receive their requests.
        """
        others = {
            entry.unique_id: entry.entry_id
            for entry in self.hass.config_entries.async_entries(
                DOMAIN, include_ignore=False, include_disabled=False
            )
            if entry.entry_id != self.config_entry.entry_id
        }
        claimed = {n.serial: others[n.serial] for n in nodes if n.serial in others}
        if claimed and claimed != self.foreign_serials:
            audit("node_serial", "rejected", self.config_entry.entry_id)
        self.foreign_serials = claimed
        return self._within_limit(tuple(n for n in nodes if n.serial not in claimed))

    def _within_limit(self, nodes: tuple[Node, ...]) -> tuple[Node, ...]:
        """Ignore new nodes beyond ``MAX_NODES``, counting those away for a while.

        A router that invents serial numbers could otherwise fill the registries.
        """
        known = set(self._detector.known_nodes) | {self.identity.serial}
        kept: list[Node] = []
        for node in nodes:
            if node.serial in known or len(known) < MAX_NODES:
                known.add(node.serial)
                kept.append(node)
        return tuple(kept)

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
        scanning = bool(snapshot.channel_scan_running) or bool(speed and speed.running)
        if scanning:
            # Only a scan or speed check makes the hub stop answering for a
            # while; any other silence is an outage and is reported as one.
            self._tolerate_until = time.monotonic() + ACTIVE_TOLERANCE_SECONDS
        if snapshot.channel_scan_running:
            # Keep looking quickly after the scan, until its channels are read.
            self._active_until = max(
                self._active_until, time.monotonic() + ACTIVE_GRACE_SECONDS
            )
        busy = scanning
        if now_installing := time.monotonic() < self._firmware_until:
            if not self._firmware_in_flight(snapshot):
                self._firmware_until = 0.0
                now_installing = False
            busy = busy or now_installing
        if busy or self._fast_polling():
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
        if self._fast_polling():
            # A node that was told to reboot is expected to be away: keep
            # asking quickly so its return is seen without back-off delay.
            self.update_interval = timedelta(
                seconds=min(self._fast, ACTIVE_POLL_SECONDS)
            )
            return
        backoff = min(self._fast * 2**self._failures, MAX_BACKOFF_SECONDS)
        jitter = random.uniform(0, backoff * 0.1)  # noqa: S311
        self.update_interval = timedelta(seconds=max(self._fast, backoff + jitter))

    def _fast_polling(self) -> bool:
        """Return True while an action or a reboot wait wants quick refreshes."""
        return bool(self._waiting) or time.monotonic() < self._active_until

    @callback
    def _poll_quickly(self) -> None:
        """Switch to the quick interval now, not after the refresh already timed."""
        self.update_interval = timedelta(seconds=min(self._fast, ACTIVE_POLL_SECONDS))
        self._schedule_refresh()

    def _publish(self, snapshot: HubSnapshot, excluded: set[str]) -> None:
        events, removed = self._detector.update(snapshot)
        # Nodes the user switched off in the options leave Home Assistant too.
        self._sync_devices(snapshot, [*removed, *sorted(excluded)])
        # Fired once the refresh finished, when entities are available again.
        self._pending_events.extend(events)

    @callback
    def _async_refresh_finished(self) -> None:
        """Fire the events of the refresh, now that its success is recorded.

        Home Assistant calls this before it updates the entities. They are
        updated here first, so an automation started by an event reads current
        states, and the event entity is available again after an outage: the
        ``event.received`` trigger ignores a change from unavailable.
        """
        super()._async_refresh_finished()
        pending, self._pending_events = self._pending_events, []
        if not pending:
            return
        self.async_update_listeners()
        for event in pending:
            self._fire(event)
        # Last: the reload unsubscribes the event entity as soon as it starts.
        if not self._mode_reload and any(
            event.type is EventType.MODE_CHANGED for event in pending
        ):
            self._mode_reload = True
            self.hass.config_entries.async_schedule_reload(self.config_entry.entry_id)

    def _sync_devices(self, snapshot: HubSnapshot, removed: list[str]) -> None:
        key: _DeviceKey = (
            tuple(
                (n.serial, n.mac, n.model, n.role, n.name, n.firmware, n.hardware)
                for n in snapshot.nodes
            ),
            tuple(removed),
        )
        if key == self._device_key:
            return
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
            register = partial(
                registry.async_get_or_create,
                config_entry_id=entry_id,
                identifiers=identifiers,
                manufacturer=MANUFACTURER,
                model=f"{full_name(node.model)} ({_ROLE_LABEL[node.role]})",
                name=node.name,
                serial_number=node.serial,
                sw_version=node.firmware,
                hw_version=node.hardware,
                via_device_id=None if node.role is NodeRole.PRIMARY else hub_id,
            )
            try:
                device = register(connections={("mac", node.mac)} if node.mac else None)
            except HomeAssistantError:
                # Two nodes report one MAC address: the serial number is enough.
                device = register()
            if node.role is NodeRole.PRIMARY:
                hub_id = device.id
            if existing is None and (area := areas.get(node.serial)):
                registry.async_update_device(device.id, area_id=area)
        for serial in removed:
            stale = registry.async_get_device_by_identifier((DOMAIN, serial), entry_id)
            if stale is not None:
                registry.async_remove_device(stale.id)
                if owner := self.foreign_serials.get(serial):
                    # Entities of the claimed device blocked those of its owner.
                    self.hass.config_entries.async_schedule_reload(owner)
        # Last, so that a failed update of the registry is tried again.
        self._device_key = key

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
        if not self.data.can_reboot(node):
            audit("reboot", "failure", self.config_entry.entry_id, _user_of(context))
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="child_reboot_not_supported"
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
        except UnknownActionError as exc:
            audit("reboot", "failure", entry_id, user_id)
            self._reboot_at.pop(serial, None)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_supported"
            ) from exc
        except LinksysError as exc:
            audit("reboot", "failure", entry_id, user_id)
            self._reboot_at.pop(serial, None)
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="reboot_failed"
            ) from exc
        audit("reboot", "success", entry_id, user_id)
        # A rebooting hub does not answer: that is an outage, never tolerated.
        self._tolerate_until = 0.0
        # The role only: a node name is user text and stays out of the log.
        _LOGGER.info("Reboot requested for a %s", _ROLE_LABEL[node.role])
        self._fire(
            LinksysEvent(EventType.NODE_REBOOT_REQUESTED, node.name, node.serial),
            context,
        )
        if wait_timeout is not None:
            await self._async_wait_online(node.serial, wait_timeout)
            return
        # Follow the restart closely, or a short one falls between two refreshes
        # and a hub that is back waits for the end of the back-off.
        self._active_until = max(
            self._active_until, time.monotonic() + REBOOT_WAIT_DEFAULT_SECONDS
        )
        self._poll_quickly()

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
        back = self._new_waiter()

        @callback
        def _check() -> None:
            online = self.node_reachable(serial)
            if watch.observe(online, time.monotonic()) and not back.done():
                back.set_result(None)

        @callback
        def _grace_over(_now: datetime) -> None:
            # Listeners only run on a change: a node that never went offline
            # is checked once more when the grace period ends.
            _check()

        # Poll quickly for the whole wait, and do not back off while it is away.
        self._waiting += 1
        self._poll_quickly()
        unsubscribe = self.async_add_listener(_check)
        cancel_grace = async_call_later(
            self.hass, REBOOT_OFFLINE_GRACE_SECONDS, _grace_over
        )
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
            cancel_grace()
            self._waiters.discard(back)
            self._waiting -= 1

    def _new_waiter(self) -> asyncio.Future[None]:
        """Return a future that an unload of the entry ends."""
        waiter: asyncio.Future[None] = self.hass.loop.create_future()
        self._waiters.add(waiter)
        return waiter

    @callback
    def _async_end_waits(self) -> None:
        """Fail every pending wait at once when the entry unloads."""
        for waiter in self._waiters:
            if not waiter.done():
                waiter.set_exception(
                    HomeAssistantError(
                        translation_domain=DOMAIN, translation_key="no_hub"
                    )
                )
        self._waiters.clear()

    async def async_start_channel_scan(
        self,
        context: Context | None = None,
        *,
        wait_timeout: float | None = None,
    ) -> None:
        """Start Channel Finder unless the hub is already scanning.

        The router finds the best channels and switches to them. With
        ``wait_timeout`` the call returns only once the ``channels_selected``
        event reports that the channels are in use.
        """
        if self.data.channel_scan_running is None:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="not_supported"
            )
        if self.data.channel_scan_running:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="channel_scan_running"
            )
        await self._async_start(
            "channel_scan",
            self.client.async_start_channel_scan,
            context,
            requested=LinksysEvent(EventType.CHANNEL_SCAN_REQUESTED),
            tolerate_silence=True,
        )
        self._detector.expect_channel_scan()
        if wait_timeout is not None:
            await self._async_wait_channels(wait_timeout)

    async def _async_wait_channels(self, limit: float) -> None:
        """Wait for the ``channels_selected`` event, or give up."""
        done = self._new_waiter()

        @callback
        def _check(event: LinksysEvent) -> None:
            if event.type is EventType.CHANNELS_SELECTED and not done.done():
                done.set_result(None)

        self._waiting += 1
        self._poll_quickly()
        unsubscribe = self.async_subscribe_events(_check)
        try:
            await asyncio.wait_for(done, limit)
        except TimeoutError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="channel_wait_timeout",
                translation_placeholders={"seconds": str(int(limit))},
            ) from exc
        finally:
            unsubscribe()
            self._waiters.discard(done)
            self._waiting -= 1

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
            "speed_test",
            self.client.async_start_speed_test,
            context,
            requested=LinksysEvent(EventType.SPEED_TEST_REQUESTED),
            tolerate_silence=True,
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
        # Set before the start: the refresh it triggers must read the install.
        self._firmware_until = time.monotonic() + limit
        try:
            await self._async_start(
                "firmware_update",
                self.client.async_update_firmware,
                context,
                busy_key="firmware_update_running",
                requested=LinksysEvent(EventType.FIRMWARE_UPDATE_REQUESTED),
                rereads_slow=True,
            )
        except HomeAssistantError:
            self._firmware_until = 0.0
            raise
        _LOGGER.info("Firmware update requested")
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
        await self._async_start(
            "firmware_check",
            self.client.async_check_firmware,
            context,
            busy_key="firmware_update_running",
            requested=LinksysEvent(EventType.FIRMWARE_CHECK_REQUESTED),
            refresh_now=True,
            rereads_slow=True,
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
            rereads_slow=True,
        )

    async def _async_wait_firmware(self, limit: float) -> None:
        """Wait until no update is pending or available and every node is back."""
        done = self._new_waiter()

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
            self._waiters.discard(done)

    async def _async_start(
        self,
        name: str,
        start: Callable[[], Awaitable[None]],
        context: Context | None,
        *,
        busy_key: str = "channel_scan_running",
        requested: LinksysEvent | None = None,
        refresh_now: bool = False,
        rereads_slow: bool = False,
        tolerate_silence: bool = False,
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
        if rereads_slow:
            # The write changed slow data: read it again on the next refresh,
            # and drop the answer of any slow read already in flight.
            self._slow_generation += 1
            self._slow_at = None
        if requested is not None:
            # Before the refresh below, so the request reads before its effect.
            self._fire(requested, context)
        # The hub may take a moment to report the run: keep polling briefly.
        self._active_until = max(
            self._active_until, time.monotonic() + ACTIVE_GRACE_SECONDS
        )
        if tolerate_silence:
            self._tolerate_until = time.monotonic() + ACTIVE_TOLERANCE_SECONDS
        self.update_interval = timedelta(seconds=min(self._fast, ACTIVE_POLL_SECONDS))
        if refresh_now:
            # A switch must show the new value at once, not after the debounce.
            await self.async_refresh()
        else:
            await self.async_request_refresh()
