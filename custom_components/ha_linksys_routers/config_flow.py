"""Config, reconfigure, reauth and options flows."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_PORT, CONF_VERIFY_SSL
from homeassistant.core import callback
from homeassistant.data_entry_flow import section
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.selector import (
    AreaSelector,
    BooleanSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .application.audit import audit
from .application.credentials import (
    async_decrypt_connection,
    async_encrypt_connection,
)
from .application.factory import create_client
from .application.onboarding import (
    OnboardingResult,
    async_pin_certificate,
    async_probe_hub,
)
from .const import (
    CONF_PIN_CERTIFICATE,
    CONF_PINNED_FINGERPRINT,
    CONF_USE_SSL,
    CONFIG_ENTRY_MINOR_VERSION,
    DEFAULT_CONSIDER_HOME,
    DEFAULT_FAST_INTERVAL,
    DEFAULT_PIN_CERTIFICATE,
    DEFAULT_SLOW_INTERVAL,
    DEFAULT_USE_SSL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    MAX_FAST_INTERVAL,
    MAX_SLOW_INTERVAL,
    MIN_FAST_INTERVAL,
    MIN_SLOW_INTERVAL,
    OPT_ALLOW_FIRMWARE_INSTALL,
    OPT_AREAS,
    OPT_CLIENT_EVENTS,
    OPT_CONSIDER_HOME,
    OPT_FAST_INTERVAL,
    OPT_INCLUDED_CHILDREN,
    OPT_SLOW_INTERVAL,
    OPT_TRACK_ALL,
    OPT_TRACKED_CLIENTS,
)
from .domain.catalog import short_name
from .domain.errors import (
    AccountLockedError,
    CannotConnectError,
    CertificateMismatchError,
    ConnectionTimeoutError,
    HostNotFoundError,
    InvalidAuthError,
    InvalidHostError,
    LinksysError,
    NotPrimaryNodeError,
    SecretUnavailableError,
    UnsupportedDeviceError,
)
from .domain.models import ConnectionSettings, Node, NodeRole
from .domain.validation import validate_host, validate_port

if TYPE_CHECKING:
    from collections.abc import Mapping

    from homeassistant.core import HomeAssistant

    from .coordinator import LinksysConfigEntry

_LOGGER = logging.getLogger(__name__)

SECTION_REFRESH = "refresh"
SECTION_NODES = "nodes"
SECTION_PRESENCE = "presence"
SECTION_FIRMWARE = "firmware"

_PASSWORD = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
)
_PORT = NumberSelector(
    NumberSelectorConfig(min=1, max=65535, step=1, mode=NumberSelectorMode.BOX)
)


def _user_schema(defaults: dict[str, Any] | None = None) -> probatio.Schema:
    d = defaults or {}
    port_key = (
        probatio.Optional(CONF_PORT, default=d[CONF_PORT])
        if CONF_PORT in d
        else probatio.Optional(CONF_PORT)
    )
    return probatio.Schema(
        {
            probatio.Required(CONF_HOST, default=d.get(CONF_HOST, "")): TextSelector(),
            port_key: _PORT,
            probatio.Required(CONF_PASSWORD): _PASSWORD,
            probatio.Required(
                CONF_USE_SSL, default=d.get(CONF_USE_SSL, DEFAULT_USE_SSL)
            ): (BooleanSelector()),
            probatio.Required(
                CONF_VERIFY_SSL, default=d.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)
            ): BooleanSelector(),
            probatio.Required(
                CONF_PIN_CERTIFICATE,
                default=d.get(CONF_PIN_CERTIFICATE, DEFAULT_PIN_CERTIFICATE),
            ): BooleanSelector(),
        }
    )


def _without_password(user_input: dict[str, Any] | None) -> dict[str, Any] | None:
    """Drop the password so a failed form never sends it back to the browser."""
    if user_input is None:
        return None
    return {k: v for k, v in user_input.items() if k != CONF_PASSWORD}


class _PasswordRequiredError(Exception):
    """Reconfigure needs a newly entered password for this change."""


def _trust_weakened(new: dict[str, Any], old: ConnectionSettings) -> bool:
    """Return True when a certificate check that protects the password is dropped."""
    if not old.use_ssl or new.get(CONF_VERIFY_SSL):
        return False
    return old.verify_ssl or (
        old.fingerprint is not None and not new.get(CONF_PIN_CERTIFICATE)
    )


def _target_changed(new: dict[str, Any], old: ConnectionSettings | None) -> bool:
    """Return True when host, port or SSL differ from the stored settings."""
    if old is None:
        return True  # the stored target cannot be read, so it cannot be kept
    try:
        host = validate_host(str(new.get(CONF_HOST, "")))
    except LinksysError:
        return False  # the probe reports the invalid host
    raw_port = new.get(CONF_PORT)
    port = None if raw_port in (None, "") else int(raw_port)
    return bool(
        host != old.host
        or (port is not None and port != old.port)
        or new.get(CONF_USE_SSL) != old.use_ssl
    )


async def _stored_settings(
    hass: HomeAssistant, data: Mapping[str, Any]
) -> ConnectionSettings | None:
    """Return the decrypted settings of an entry, or None when unreadable."""
    try:
        return await async_decrypt_connection(hass, data)
    except SecretUnavailableError:
        return None


def _error_key(exc: LinksysError) -> str:
    """Translate a domain error into a form error key."""
    if isinstance(exc, ConnectionTimeoutError):
        return "timeout"
    if isinstance(exc, HostNotFoundError):
        return "cannot_resolve"
    if isinstance(exc, CannotConnectError):
        _LOGGER.warning("Could not reach the router: %s", exc or "no detail")
        return "cannot_connect"
    if isinstance(exc, CertificateMismatchError):
        return "certificate_changed"
    if isinstance(exc, InvalidAuthError):
        return "invalid_auth"
    if isinstance(exc, AccountLockedError):
        return "account_locked"
    if isinstance(exc, UnsupportedDeviceError):
        _LOGGER.warning(
            "The address did not answer like a Linksys router: %s", exc or "n/a"
        )
        return "unsupported_device"
    if isinstance(exc, NotPrimaryNodeError):
        return "not_primary_node"
    if isinstance(exc, InvalidHostError):
        return "invalid_host"
    if isinstance(exc, SecretUnavailableError):
        return "secret_unavailable"
    _LOGGER.warning("Hub setup failed with an unmapped error: %r", exc)
    return "unknown"


def _slot_key(text: str, slot: int) -> str:
    """Return a form key that displays as ``text`` but is unique per node slot.

    Form keys must be unique, yet every node should show the same "Area" and
    "Remove node" labels. Invisible zero-width spaces make the keys differ
    without changing what is displayed, so no translation lookup is needed.
    """
    return text + "\u200b" * slot


def _name_key(slot: int) -> str:
    """Form key of a node's name input, displayed as "Name"."""
    return _slot_key("Name", slot)


def _area_key(slot: int) -> str:
    """Form key of a node's area picker, displayed as "Assign area"."""
    return _slot_key("Assign area", slot)


def _remove_key(slot: int) -> str:
    """Form key of a node's remove switch, displayed as "Remove node"."""
    return _slot_key("Remove node", slot)


def _node_label(node: Node) -> str:
    return f"{node.name} ({node.model} {node.serial[-4:]})"


class LinksysConfigFlow(ConfigFlow, domain=DOMAIN):
    """Guided setup of one Linksys hub."""

    VERSION = 1
    MINOR_VERSION = CONFIG_ENTRY_MINOR_VERSION

    def __init__(self) -> None:
        """Initialise flow state."""
        self._data: dict[str, Any] = {}
        self._probe: OnboardingResult | None = None

    async def _async_probe(self, user_input: dict[str, Any]) -> OnboardingResult:
        """Validate input and probe the hub, raising a domain error on failure.

        ``user_input`` carries the password in clear text; ``CONF_PASSWORD`` in the
        flow data is the encrypted form, stored only after a successful probe.
        """
        host = validate_host(user_input[CONF_HOST])
        raw_port = user_input.get(CONF_PORT)
        port = validate_port(
            None if raw_port in (None, "") else int(raw_port),
            use_ssl=user_input[CONF_USE_SSL],
        )
        # Stored exactly as entered; the port never changes these values.
        use_ssl = user_input[CONF_USE_SSL]
        verify_ssl = user_input.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)
        # Trust on first use: learn the router's own certificate now, then insist
        # on it for the probe and every later request. A pin made earlier (reauth)
        # is kept. Verification, when on, replaces the pin.
        fingerprint: str | None = None
        if use_ssl and not verify_ssl:
            fingerprint = user_input.get(CONF_PINNED_FINGERPRINT)
            if fingerprint is None and user_input.get(
                CONF_PIN_CERTIFICATE, DEFAULT_PIN_CERTIFICATE
            ):
                fingerprint = await async_pin_certificate(self.hass, host, port)
        client = create_client(
            self.hass,
            host,
            port,
            use_ssl=use_ssl,
            verify_ssl=verify_ssl,
            password=user_input[CONF_PASSWORD],
            fingerprint=fingerprint,
        )
        result = await async_probe_hub(client)
        self._data = await async_encrypt_connection(
            self.hass,
            ConnectionSettings(
                host=host,
                port=port,
                use_ssl=use_ssl,
                verify_ssl=verify_ssl,
                password=user_input[CONF_PASSWORD],
                fingerprint=fingerprint,
            ),
        )
        return result

    def _audit_new_settings(self, event: str, entry_id: str | None = None) -> None:
        """Record a connection saved with weaker transport protection."""
        if not self._data[CONF_USE_SSL]:
            audit(f"{event}_plain_http", "accepted", entry_id)
        elif self._data.get(CONF_PINNED_FINGERPRINT):
            audit(f"{event}_certificate_pinned", "accepted", entry_id)
        elif not self._data[CONF_VERIFY_SSL]:
            audit(f"{event}_certificate_check_off", "accepted", entry_id)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Collect connection details and validate them."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                self._probe = await self._async_probe(user_input)
            except LinksysError as exc:
                audit("setup", "rejected")
                errors["base"] = _error_key(exc)
                if isinstance(exc, InvalidHostError):
                    errors = {CONF_HOST: "invalid_host"}
            else:
                known = await self.async_set_unique_id(self._probe.identity.serial)
                if known is not None:
                    audit("reconfiguration", "success", known.entry_id)
                    self._audit_new_settings("reconfiguration", known.entry_id)
                # The stored password is never sent to an address the user has
                # not just authenticated against: update the password with it.
                self._abort_if_unique_id_configured(updates=dict(self._data))
                identity = self._probe.identity
                self._audit_new_settings("setup")
                model = short_name(identity.model)
                return self.async_create_entry(
                    title=f"Linksys {model} {identity.serial[-4:]}",
                    data=self._data,
                )
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                _user_schema(), _without_password(user_input)
            ),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change host, port, SSL or password of an existing hub."""
        entry = self._get_reconfigure_entry()
        stored = await _stored_settings(self.hass, entry.data)
        errors: dict[str, str] = {}
        if user_input is not None:
            merged = dict(user_input)
            try:
                if not merged.get(CONF_PASSWORD):
                    if (
                        stored is None
                        or _target_changed(merged, stored)
                        or _trust_weakened(merged, stored)
                    ):
                        errors["base"] = (
                            "secret_unavailable"
                            if stored is None
                            else "password_required"
                        )
                        raise _PasswordRequiredError
                    merged[CONF_PASSWORD] = stored.password
                    # Only the pinned router gets the stored password; pinning a
                    # new certificate takes the password again.
                    merged[CONF_PINNED_FINGERPRINT] = stored.fingerprint
                result = await self._async_probe(merged)
            except _PasswordRequiredError:
                pass
            except CertificateMismatchError:
                audit("reconfiguration", "rejected", entry.entry_id)
                errors["base"] = "password_required"
            except LinksysError as exc:
                audit("reconfiguration", "rejected", entry.entry_id)
                errors["base"] = _error_key(exc)
                if isinstance(exc, InvalidHostError):
                    errors = {CONF_HOST: "invalid_host"}
            else:
                await self.async_set_unique_id(result.identity.serial)
                self._abort_if_unique_id_mismatch(reason="wrong_hub")
                audit("reconfiguration", "success", entry.entry_id)
                self._audit_new_settings("reconfiguration", entry.entry_id)
                return self.async_update_reload_and_abort(
                    entry, data_updates=self._data
                )
        defaults: dict[str, Any] = {
            CONF_HOST: stored.host if stored else "",
            CONF_PORT: stored.port if stored else 443,
            CONF_USE_SSL: entry.data.get(CONF_USE_SSL, True),
            CONF_VERIFY_SSL: entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
            CONF_PIN_CERTIFICATE: bool(entry.data.get(CONF_PINNED_FINGERPRINT)),
        }
        schema = probatio.Schema(
            {
                probatio.Required(
                    CONF_HOST, default=defaults[CONF_HOST]
                ): TextSelector(),
                probatio.Optional(CONF_PORT, default=defaults[CONF_PORT]): _PORT,
                probatio.Optional(CONF_PASSWORD): _PASSWORD,
                probatio.Required(CONF_USE_SSL, default=defaults[CONF_USE_SSL]): (
                    BooleanSelector()
                ),
                probatio.Required(
                    CONF_VERIFY_SSL, default=defaults[CONF_VERIFY_SSL]
                ): BooleanSelector(),
                probatio.Required(
                    CONF_PIN_CERTIFICATE, default=defaults[CONF_PIN_CERTIFICATE]
                ): BooleanSelector(),
            }
        )
        return self.async_show_form(
            step_id="reconfigure", data_schema=schema, errors=errors
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        """Start reauthentication after the hub rejected the password."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new password and validate it before saving."""
        entry = self._get_reauth_entry()
        stored = await _stored_settings(self.hass, entry.data)
        errors: dict[str, str] = {}
        if user_input is not None and stored is None:
            # Without the key the target is unknown: only a reconfigure can fix it.
            return self.async_abort(reason="reauth_needs_reconfigure")
        if user_input is not None and stored is not None:
            # The pin made at setup is kept: a new password never re-trusts a
            # certificate. A pin that no longer matches is a reconfigure matter.
            merged = {
                CONF_HOST: stored.host,
                CONF_PORT: stored.port,
                CONF_USE_SSL: stored.use_ssl,
                CONF_VERIFY_SSL: stored.verify_ssl,
                CONF_PASSWORD: user_input[CONF_PASSWORD],
                CONF_PINNED_FINGERPRINT: stored.fingerprint,
                CONF_PIN_CERTIFICATE: stored.fingerprint is not None,
            }
            try:
                result = await self._async_probe(merged)
            except LinksysError as exc:
                audit("reauthentication", "rejected", entry.entry_id)
                errors["base"] = _error_key(exc)
            else:
                await self.async_set_unique_id(result.identity.serial)
                self._abort_if_unique_id_mismatch(reason="wrong_hub")
                audit("reauthentication", "success", entry.entry_id)
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_PASSWORD: self._data[CONF_PASSWORD]}
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=probatio.Schema({probatio.Required(CONF_PASSWORD): _PASSWORD}),
            errors=errors,
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> LinksysOptionsFlow:
        """Return the options flow."""
        return LinksysOptionsFlow()


class LinksysOptionsFlow(OptionsFlowWithReload):
    """Intervals, node inclusion, areas and presence tracking."""

    config_entry: LinksysConfigEntry

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Edit options, grouped into mesh nodes, refresh and presence cards."""
        entry = self.config_entry
        coordinator = getattr(entry, "runtime_data", None)
        nodes = coordinator.all_nodes if coordinator else ()
        clients = coordinator.data.clients if coordinator else ()
        labels = {n.serial: _node_label(n) for n in nodes}
        if user_input is not None:
            options = self._build_options(user_input, nodes, labels)
            self._apply_areas(options[OPT_AREAS], entry.options.get(OPT_AREAS, {}))
            self._apply_names(user_input, nodes, labels)
            audit("options", "success", entry.entry_id)
            return self.async_create_entry(data=options)

        opts = entry.options
        refresh = {
            probatio.Required(
                OPT_FAST_INTERVAL,
                default=opts.get(OPT_FAST_INTERVAL, DEFAULT_FAST_INTERVAL),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_FAST_INTERVAL,
                    max=MAX_FAST_INTERVAL,
                    step=1,
                    unit_of_measurement="s",
                    mode=NumberSelectorMode.BOX,
                )
            ),
            probatio.Required(
                OPT_SLOW_INTERVAL,
                default=opts.get(OPT_SLOW_INTERVAL, DEFAULT_SLOW_INTERVAL),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SLOW_INTERVAL,
                    max=MAX_SLOW_INTERVAL,
                    step=1,
                    unit_of_measurement="min",
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }
        # The frontend draws sections in schema order: Mesh nodes come first.
        schema: dict[Any, Any] = {}
        if nodes:
            schema[probatio.Required(SECTION_NODES)] = section(
                probatio.Schema(self._node_fields(nodes, labels)),
                {"collapsed": False},
            )
        schema[probatio.Required(SECTION_REFRESH)] = section(
            probatio.Schema(refresh), {"collapsed": False}
        )
        presence: dict[Any, Any] = {
            probatio.Optional(
                OPT_CLIENT_EVENTS, default=opts.get(OPT_CLIENT_EVENTS, False)
            ): BooleanSelector(),
            probatio.Optional(
                OPT_TRACK_ALL, default=opts.get(OPT_TRACK_ALL, False)
            ): BooleanSelector(),
        }
        if clients:
            listed = {c.mac for c in clients}
            # Keep tracked clients that are offline right now selectable.
            absent = [m for m in opts.get(OPT_TRACKED_CLIENTS, []) if m not in listed]
            presence[
                probatio.Optional(
                    OPT_TRACKED_CLIENTS, default=opts.get(OPT_TRACKED_CLIENTS, [])
                )
            ] = SelectSelector(
                SelectSelectorConfig(
                    options=[
                        SelectOptionDict(value=c.mac, label=c.name) for c in clients
                    ]
                    + [SelectOptionDict(value=m, label=m) for m in absent],
                    multiple=True,
                )
            )
        presence[
            probatio.Optional(
                OPT_CONSIDER_HOME,
                default=opts.get(OPT_CONSIDER_HOME, DEFAULT_CONSIDER_HOME),
            )
        ] = NumberSelector(
            NumberSelectorConfig(
                min=0,
                max=3600,
                step=1,
                unit_of_measurement="s",
                mode=NumberSelectorMode.BOX,
            )
        )
        schema[probatio.Required(SECTION_PRESENCE)] = section(
            probatio.Schema(presence), {"collapsed": True}
        )
        schema[probatio.Optional(SECTION_FIRMWARE)] = section(
            probatio.Schema(
                {
                    probatio.Optional(
                        OPT_ALLOW_FIRMWARE_INSTALL,
                        default=opts.get(OPT_ALLOW_FIRMWARE_INSTALL, False),
                    ): BooleanSelector()
                }
            ),
            {"collapsed": True},
        )
        return self.async_show_form(step_id="init", data_schema=probatio.Schema(schema))

    def _node_fields(
        self, nodes: tuple[Node, ...], labels: dict[str, str]
    ) -> dict[Any, Any]:
        """Build the fields of the Mesh nodes card: name, area, remove per node."""
        opts = self.config_entry.options
        included = opts.get(OPT_INCLUDED_CHILDREN)
        saved_areas = opts.get(OPT_AREAS, {})
        registry = dr.async_get(self.hass)
        fields: dict[Any, Any] = {}
        for slot, node in enumerate(nodes, 1):
            label = labels[node.serial]
            # A literal value is serialised as a constant: the frontend draws its
            # name as plain text, giving each node a title above its inputs. The
            # value stays empty because the frontend prints "name: value".
            fields[probatio.Optional(label)] = ""
            device = registry.async_get_device_by_identifier(
                (DOMAIN, node.serial), self.config_entry.entry_id
            )
            name = (device.name_by_user if device else None) or node.name
            area = device.area_id if device and device.area_id else None
            area = area or saved_areas.get(node.serial)
            fields[probatio.Optional(_name_key(slot), default=name)] = TextSelector()
            area_key = _area_key(slot)
            fields[
                probatio.Optional(area_key, description={"suggested_value": area})
                if area
                else probatio.Optional(area_key)
            ] = AreaSelector()
            if node.role is NodeRole.CHILD:
                removed = included is not None and node.serial not in included
                fields[probatio.Optional(_remove_key(slot), default=removed)] = (
                    BooleanSelector()
                )
        return fields

    def _build_options(
        self,
        user_input: dict[str, Any],
        nodes: tuple[Node, ...],
        labels: dict[str, str],
    ) -> dict[str, Any]:
        prior = self.config_entry.options
        refresh = user_input.get(SECTION_REFRESH, {})
        presence = user_input.get(SECTION_PRESENCE, {})
        firmware = user_input.get(SECTION_FIRMWARE, {})
        mesh = user_input.get(SECTION_NODES, {})
        options: dict[str, Any] = {
            OPT_FAST_INTERVAL: int(refresh[OPT_FAST_INTERVAL]),
            OPT_SLOW_INTERVAL: int(refresh[OPT_SLOW_INTERVAL]),
            OPT_CLIENT_EVENTS: presence.get(OPT_CLIENT_EVENTS, False),
            OPT_TRACK_ALL: presence.get(OPT_TRACK_ALL, False),
            OPT_TRACKED_CLIENTS: list(
                presence.get(OPT_TRACKED_CLIENTS, prior.get(OPT_TRACKED_CLIENTS, []))
            ),
            OPT_CONSIDER_HOME: int(
                presence.get(OPT_CONSIDER_HOME, DEFAULT_CONSIDER_HOME)
            ),
            OPT_AREAS: self._merge_areas(mesh, nodes),
            OPT_ALLOW_FIRMWARE_INSTALL: firmware.get(OPT_ALLOW_FIRMWARE_INSTALL, False),
        }
        children = [n for n in nodes if n.role is NodeRole.CHILD]
        if children:
            slots = {n.serial: i for i, n in enumerate(nodes, 1)}
            options[OPT_INCLUDED_CHILDREN] = [
                *self._unlisted_included(nodes),
                *(
                    n.serial
                    for n in children
                    if not mesh.get(_remove_key(slots[n.serial]), False)
                ),
            ]
        elif OPT_INCLUDED_CHILDREN in prior:
            options[OPT_INCLUDED_CHILDREN] = prior[OPT_INCLUDED_CHILDREN]
        return options

    def _unlisted_included(self, nodes: tuple[Node, ...]) -> list[str]:
        """Return included nodes the form did not show (a child rebooting now).

        Like the areas, their choice is kept: a node that is away while the
        options are saved must not be dropped for good. Without a saved list
        every known node was included.
        """
        shown = {n.serial for n in nodes}
        prior = self.config_entry.options.get(OPT_INCLUDED_CHILDREN)
        if prior is None:
            registry = dr.async_get(self.hass)
            devices = dr.async_entries_for_config_entry(
                registry, self.config_entry.entry_id
            )
            prior = [
                serial
                for device in devices
                for domain, serial in device.identifiers
                if domain == DOMAIN
            ]
        return [serial for serial in prior if serial not in shown]

    def _merge_areas(
        self, mesh: dict[str, Any], nodes: tuple[Node, ...]
    ) -> dict[str, str]:
        """Keep areas of nodes not shown in the form; update the shown ones."""
        areas = dict(self.config_entry.options.get(OPT_AREAS, {}))
        for slot, node in enumerate(nodes, 1):
            if area := mesh.get(_area_key(slot)):
                areas[node.serial] = area
            else:
                areas.pop(node.serial, None)
        return areas

    def _apply_names(
        self,
        user_input: dict[str, Any],
        nodes: tuple[Node, ...],
        labels: dict[str, str],
    ) -> None:
        """Store a changed node name as the device's user-chosen name."""
        registry = dr.async_get(self.hass)
        mesh = user_input.get(SECTION_NODES, {})
        for slot, node in enumerate(nodes, 1):
            wanted = str(mesh.get(_name_key(slot), "")).strip()
            device = registry.async_get_device_by_identifier(
                (DOMAIN, node.serial), self.config_entry.entry_id
            )
            if device is None:
                continue
            new = wanted if wanted and wanted != node.name else None
            if new != device.name_by_user:
                registry.async_update_device(device.id, name_by_user=new)

    def _apply_areas(self, new: dict[str, str], old: dict[str, str]) -> None:
        """Push explicit area changes to the device registry."""
        registry = dr.async_get(self.hass)
        for serial, area_id in new.items():
            if old.get(serial) == area_id:
                continue
            device = registry.async_get_device_by_identifier(
                (DOMAIN, serial), self.config_entry.entry_id
            )
            if device is not None:
                registry.async_update_device(device.id, area_id=area_id)
