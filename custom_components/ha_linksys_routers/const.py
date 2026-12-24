"""Shared constants for the Linksys Routers integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "ha_linksys_routers"
MANUFACTURER = "Linksys"

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.DEVICE_TRACKER,
    Platform.EVENT,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.UPDATE,
]

CONF_USE_SSL = "use_ssl"
# SHA-256 of the router certificate (hex) trusted on first use; absent = no pin.
CONF_PINNED_FINGERPRINT = "pinned_fingerprint"
# Form-only switch: trust the certificate the router presents now.
CONF_PIN_CERTIFICATE = "pin_certificate"
# Config entry values stored as ciphertext (the port as text).
SENSITIVE_KEYS = ("host", "port", "password")

DEFAULT_USE_SSL = True
DEFAULT_VERIFY_SSL = False
DEFAULT_PIN_CERTIFICATE = True
CONFIG_ENTRY_MINOR_VERSION = 3

OPT_FAST_INTERVAL = "fast_interval"
OPT_SLOW_INTERVAL = "slow_interval"
OPT_INCLUDED_CHILDREN = "included_children"
OPT_AREAS = "areas"
OPT_TRACKED_CLIENTS = "tracked_clients"
OPT_TRACK_ALL = "track_all_clients"
OPT_CONSIDER_HOME = "consider_home"
OPT_CLIENT_EVENTS = "client_events"
OPT_ALLOW_FIRMWARE_INSTALL = "allow_firmware_install"

DEFAULT_FAST_INTERVAL = 60
MIN_FAST_INTERVAL = 15
MAX_FAST_INTERVAL = 600
DEFAULT_SLOW_INTERVAL = 30
MIN_SLOW_INTERVAL = 5
MAX_SLOW_INTERVAL = 1440
DEFAULT_CONSIDER_HOME = 180
MAX_BACKOFF_SECONDS = 300
# Limits on what one router can create, far above any real mesh or home network.
MAX_NODES = 32
MAX_TRACKERS = 1000
REBOOT_COOLDOWN_SECONDS = 60
# Waiting for a rebooted node: default and allowed timeout, and how long a
# node that was never seen offline is given before it counts as back.
REBOOT_WAIT_DEFAULT_SECONDS = 300
REBOOT_WAIT_MIN_SECONDS = 30
REBOOT_WAIT_MAX_SECONDS = 1800
REBOOT_OFFLINE_GRACE_SECONDS = 120
# Waiting for a firmware install to finish: default and allowed timeout.
FIRMWARE_WAIT_DEFAULT_SECONDS = 1200
FIRMWARE_WAIT_MIN_SECONDS = 60
FIRMWARE_WAIT_MAX_SECONDS = 3600
# Waiting for Channel Finder to choose and apply channels: default and allowed
# timeout. A scan alone took 5 to 6 minutes on an MX2000.
CHANNEL_WAIT_DEFAULT_SECONDS = 900
CHANNEL_WAIT_MIN_SECONDS = 60
CHANNEL_WAIT_MAX_SECONDS = 3600
# After a firmware check is requested, the router's answer is read this long.
FIRMWARE_CHECK_WAIT_SECONDS = 90
ACTIVE_POLL_SECONDS = 5
ACTIVE_GRACE_SECONDS = 30
# The hub can stop answering while it runs a speed check or channel scan.
ACTIVE_TOLERANCE_SECONDS = 300

EVENT_BUS_NAME = "ha_linksys_routers_event"
SERVICE_REBOOT_NODE = "reboot_node"
SERVICE_UPDATE_FIRMWARE = "update_firmware"
SERVICE_CHECK_FIRMWARE = "check_firmware"
SERVICE_FIND_CHANNELS = "find_channels"
SERVICE_REFRESH_NOW = "refresh_now"
SERVICE_ROTATE_KEY = "rotate_secret_key"

ISSUE_ACCOUNT_LOCKED = "account_locked"
ISSUE_CERT_VERIFICATION_DISABLED = "certificate_verification_disabled"
ISSUE_PLAIN_HTTP = "plain_http"
ISSUE_CERTIFICATE_CHANGED = "certificate_changed"
# The whole setup probe (identity, credentials, nodes) must finish within this.
PROBE_TIMEOUT_SECONDS = 30

# Settings the integration can switch, by the key used in events and switches.
SETTING_UPNP = "upnp"
SETTING_DFS = "dfs"

# Entity keys that only make sense when the hub routes (not in bridge mode).
ROUTER_ONLY_KEYS = frozenset({"clients_total", "client_events"})
