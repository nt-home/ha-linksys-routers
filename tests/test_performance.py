"""Performance and soak checks against the emulated router (TEST-1)."""

from __future__ import annotations

import gc
import time
import tracemalloc

import pytest
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry

from custom_components.ha_linksys_routers.const import DEFAULT_FAST_INTERVAL
from tests.emulator.server import Emulator
from tests.test_platforms import _setup

# The emulator answers after this delay, like a small router CPU would.
DEVICE_LATENCY = 0.005
GROWTH_LIMIT_BYTES = 100_000


@pytest.mark.perf
async def test_p95_refresh_is_under_half_the_interval(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """The 95th percentile refresh duration stays below 50 percent of the interval."""
    coordinator = await _setup(hass, mock_entry)
    emulator.delay = DEVICE_LATENCY
    samples: list[float] = []
    for _ in range(100):
        started = time.perf_counter()
        await coordinator.async_refresh()
        samples.append(time.perf_counter() - started)
    assert coordinator.last_update_success
    samples.sort()
    assert samples[94] < DEFAULT_FAST_INTERVAL * 0.5


@pytest.mark.soak
async def test_memory_owned_by_the_package_stays_bounded(
    hass: HomeAssistant, mock_entry: MockConfigEntry, emulator: Emulator
) -> None:
    """Repeated refreshes do not grow memory allocated by the integration."""
    coordinator = await _setup(hass, mock_entry)
    for _ in range(100):
        await coordinator.async_refresh()
    await hass.async_block_till_done()
    only_package = [tracemalloc.Filter(True, "*/custom_components/*", all_frames=False)]
    gc.collect()
    tracemalloc.start(1)
    try:
        before = tracemalloc.take_snapshot().filter_traces(only_package)
        for _ in range(500):
            await coordinator.async_refresh()
        await hass.async_block_till_done()
        gc.collect()
        after = tracemalloc.take_snapshot().filter_traces(only_package)
    finally:
        tracemalloc.stop()
    growth = sum(stat.size_diff for stat in after.compare_to(before, "filename"))
    assert coordinator.last_update_success
    assert growth < GROWTH_LIMIT_BYTES
