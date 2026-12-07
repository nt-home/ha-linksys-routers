"""Tests for the Ethernet port and setting-flag mappers."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.ha_linksys_routers.domain.models import EthernetPorts
from custom_components.ha_linksys_routers.infrastructure import mapper


def test_ports_from_a_live_shaped_answer() -> None:
    """The MR7350 answer maps to one WAN and four LAN link states."""
    ports = mapper.map_ethernet_ports(
        {
            "wanPortConnection": "1Gbps",
            "lanPortConnections": ["None", "None", "None", "100Mbps"],
        }
    )
    assert ports == EthernetPorts(
        wan="1gbps", lan=("no_link", "no_link", "no_link", "100mbps")
    )


def test_ports_normalise_spacing_case_and_unknown_words() -> None:
    """Spaces and case are ignored; an unknown word becomes "other"."""
    ports = mapper.map_ethernet_ports(
        {"wanPortConnection": "2.5 GBPS", "lanPortConnections": ["warp", 7, None]}
    )
    assert ports == EthernetPorts(wan="2_5gbps", lan=("other", "other", "other"))


@pytest.mark.parametrize(
    "output",
    [{}, {"lanPortConnections": "1Gbps"}, {"wanPortConnection": "  "}],
)
def test_ports_none_when_nothing_is_reported(output: dict[str, Any]) -> None:
    """A missing or wrongly typed answer gives None, not zero ports."""
    assert mapper.map_ethernet_ports(output) is None


def test_ports_are_capped() -> None:
    """A hostile answer cannot create an unbounded number of ports."""
    ports = mapper.map_ethernet_ports({"lanPortConnections": ["1Gbps"] * 5000})
    assert ports is not None
    assert len(ports.lan) == 32


@pytest.mark.parametrize(
    ("value", "expected"),
    [(True, True), (False, False), ("true", None), (1, None), (None, None)],
)
def test_flag_accepts_only_booleans(value: Any, expected: bool | None) -> None:
    """A setting flag is a real boolean or unknown."""
    assert mapper.map_flag({"isUPnPEnabled": value}, "isUPnPEnabled") is expected
    assert mapper.map_flag({}, "isUPnPEnabled") is None


def test_link_states_are_valid_translation_keys() -> None:
    """Every state is a translation key hassfest accepts and has a label."""
    import json  # noqa: PLC0415
    import re  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415

    from custom_components.ha_linksys_routers.domain.models import (  # noqa: PLC0415
        LINK_OTHER,
        LINK_STATES,
    )

    root = Path(__file__).parents[2] / "custom_components" / "ha_linksys_routers"
    strings = json.loads((root / "strings.json").read_text(encoding="utf-8"))
    sensor = strings["entity"]["sensor"]
    for state in (*LINK_STATES, LINK_OTHER):
        assert re.fullmatch(r"[a-z0-9]([a-z0-9_-]*[a-z0-9])?", state)
        assert state in sensor["wan_port"]["state"]
        assert state in sensor["lan_port"]["state"]
