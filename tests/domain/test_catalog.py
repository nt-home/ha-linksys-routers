"""Tests for the product family catalog and the services lookup."""

from __future__ import annotations

import pytest

from custom_components.ha_linksys_routers.domain.catalog import (
    ProductFamily,
    family_of,
    full_name,
    short_name,
)
from custom_components.ha_linksys_routers.domain.models import HubIdentity


@pytest.mark.parametrize(
    ("model", "family"),
    [
        ("MR73", ProductFamily.MAX_STREAM_MR),
        ("mr7350", ProductFamily.MAX_STREAM_MR),
        ("MR9600", ProductFamily.MAX_STREAM_MR),
        ("MX4200", ProductFamily.VELOP_MX),
        ("WHW03", ProductFamily.UNKNOWN),
        ("", ProductFamily.UNKNOWN),
    ],
)
def test_family_of(model: str, family: ProductFamily) -> None:
    """The family follows the model-number prefix."""
    assert family_of(model) is family


def test_names_for_known_and_unknown_models() -> None:
    """A known model gets its marketing names; an unknown one keeps its number."""
    assert short_name("MR73") == "MR7350"
    assert full_name("MR73") == "MR7350 MAX-STREAM AX1800"
    assert short_name("MR9600") == "MR9600"
    assert full_name("MX4200") == "MX4200"


def test_identity_family_and_offers() -> None:
    """Services match by path without the version suffix; none offers nothing."""
    identity = HubIdentity(
        serial="S",
        model="MR73",
        firmware="1",
        services=frozenset(
            {
                "http://linksys.com/jnap/router/Router10",
                "http://linksys.com/jnap/routerupnp/RouterUPnP2",
            }
        ),
    )
    assert identity.family is ProductFamily.MAX_STREAM_MR
    assert identity.offers("router/Router")
    assert identity.offers("routerupnp/RouterUPnP")
    assert not identity.offers("guestnetwork/GuestNetwork")
    assert not HubIdentity(serial="S", model="MX1", firmware="1").offers("router/")
