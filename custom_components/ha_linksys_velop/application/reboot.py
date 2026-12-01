"""Decide when a rebooted node counts as back online."""

from __future__ import annotations


class RebootWatch:
    """Follow one node through a reboot, from the request to its return.

    A reboot is complete once the node was seen offline and is online again.
    The router can take a while to notice a node that is gone, and a fast
    reboot may finish before the next refresh, so a node never seen offline
    also counts once ``grace`` seconds passed and it reports online.
    """

    def __init__(self, started: float, grace: float) -> None:
        """Start watching at the monotonic time ``started``."""
        self._started = started
        self._grace = grace
        self.seen_offline = False

    def observe(self, online: bool, now: float) -> bool:
        """Record one refresh and return True when the node is back online."""
        if not online:
            self.seen_offline = True
            return False
        return self.seen_offline or now - self._started >= self._grace
