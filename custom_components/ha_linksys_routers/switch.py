"""Switch platform: UPnP and DFS, for routers that report and accept them."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.const import EntityCategory

from .const import SETTING_DFS, SETTING_UPNP
from .domain.models import NodeRole
from .entity import LinksysEntity, async_add_node_entities

if TYPE_CHECKING:
    from collections.abc import Callable

    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity import Entity
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import LinksysConfigEntry, LinksysCoordinator
    from .domain.models import HubSettings, Node

PARALLEL_UPDATES = 1


class LinksysSettingSwitch(LinksysEntity, SwitchEntity):
    """An on/off router setting that the router lets this integration change."""

    _attr_entity_category = EntityCategory.CONFIG

    def __init__(
        self,
        coordinator: LinksysCoordinator,
        serial: str,
        key: str,
        value_fn: Callable[[HubSettings], bool | None],
    ) -> None:
        """Create the switch for the setting ``key``."""
        super().__init__(coordinator, serial, f"{key}_switch")
        self._setting = key
        self._value_fn = value_fn

    @property
    def is_on(self) -> bool | None:
        """Return the setting, or None when the router stops reporting it."""
        settings = self.snapshot.settings
        return None if settings is None else self._value_fn(settings)

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Switch the setting on."""
        await self.async_require_admin()
        await self.coordinator.async_set_setting(self._setting, True, self._context)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Switch the setting off."""
        await self.async_require_admin()
        await self.coordinator.async_set_setting(self._setting, False, self._context)


SETTING_SWITCHES: tuple[tuple[str, Callable[[HubSettings], bool | None]], ...] = (
    (SETTING_UPNP, lambda s: s.upnp_enabled),
    (SETTING_DFS, lambda s: s.dfs_enabled),
)


def _factory(coordinator: LinksysCoordinator, node: Node) -> list[Entity]:
    settings = coordinator.data.settings
    if node.role is not NodeRole.PRIMARY or settings is None:
        return []
    return [
        LinksysSettingSwitch(coordinator, node.serial, key, value_fn)
        for key, value_fn in SETTING_SWITCHES
        if value_fn(settings) is not None
    ]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LinksysConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the setting switches of the primary node."""
    async_add_node_entities(entry, async_add_entities, _factory)
