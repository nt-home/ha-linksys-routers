# Changelog

All notable changes follow [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [4.2.6] - 2026-12-31

### Added

- Test that `hacs.json` names the archive that the release workflow publishes

### Changed

- The Marketplace and HACS install the attested `ha_linksys_routers.zip` of the release instead of the source files (`zip_release` in `hacs.json`)
- Repeated config flow texts in `strings.json` are references, as hassfest asks; the displayed texts stay the same
- Ruff checks docstrings (rule family `D`), and every module, class and function has one
- Changed the version to 4.2.6 in `manifest.json` and `pyproject.toml`; the minimum Home Assistant version stays 2026.11

### Security

- Private vulnerability reporting is on for the repository, as `SECURITY.md` describes

## [4.2.5] - 2026-12-31

### Added

- Permission rules for Claude Code in `.claude/settings.json`: a push, tag or release needs a confirmation, and key and `.env` files cannot be read
- CI checks for identical translation files, full coverage of the config flow and diagnostics, blocking calls on the event loop and advisories in the runtime requirements, and a non-blocking job against the Home Assistant beta

### Changed

- `CLAUDE.md` is now `AGENTS.md`, rewritten for this integration, so other coding agents can read it too
- A pull request needs no approval from a second person while the project has one maintainer; `main` requires the CI, hassfest and HACS checks instead (Decision D-20)
- hassfest and the HACS validation run every night and on demand instead of once a week
- Changed the version to 4.2.5 in `manifest.json` and `pyproject.toml`; the minimum Home Assistant version stays 2026.11

### Fixed

- The technical requirements document has its intended name again, without a doubled `.md` ending, so every reference to it opens
- The 4.2.3 section, which 4.2.4 had dropped from this changelog
- Three options flow tests use a config entry in the current format, because Home Assistant 2027.1 refuses the options of an entry that is not migrated

### Security

- Secret scanning with push protection is on for the repository, and git ignores `*.key` files

## [4.2.4] - 2026-12-28

### Added

- Channels heard by other nodes, per node, in the diagnostics download
- Tests for a node or radio that the router leaves out of its channel list, and a hostile neighbour scan payload

### Changed

- Changed the version to 4.2.4 in `manifest.json` and `pyproject.toml`; the minimum Home Assistant version stays 2026.11

### Fixed

- An online node that the router leaves out of its channel list, such as an MX2000 child node with a wired backhaul, had no **Mesh channel** sensors; they now show the channel other nodes hear it on, or `unknown` when none does
- A single radio without a reported channel now has a sensor that is `unknown` instead of no sensor

## [4.2.3] - 2026-12-25

### Changed

- Dependabot skips major `habluetooth` updates until the test plugin supports them
- Updated mypy to 2.5.0 and pylint to 4.2.1 for the test tooling
- Changed the version to 4.2.3 in `manifest.json` and `pyproject.toml`; the minimum Home Assistant version stays 2026.11

### Fixed

- Pinned `habluetooth` to 7.2.1 to match `pytest-homeassistant`; version 10.0.1 removed the function the test fixture patches, so every test errored on `main`

## [4.2.2] - 2026-12-24

### Changed

- The `reboot_node` action says that the router cannot restart a child node, and what to do instead, when that is the case; nothing is sent to the router
- Changed the version to 4.2.2 in `manifest.json` and `pyproject.toml`; the minimum Home Assistant version stays 2026.11

### Removed

- The **Reboot** button of child nodes on routers that cannot restart them, such as an MX2000 on firmware 1.1.7.210469, where it always failed; remove it from dashboards and automations. The button of the primary node stays

### Fixed

- A child node has a **Reboot** button only when the router advertises the matching service (`core/Core8`), the same rule as in the Linksys app

## [4.2.1] - 2026-12-24

### Added

- Regression tests for refused actions, several routers, hostile names and numbers, invented nodes, certificate changes, key rotation and the router address in logs

### Changed

- After replacing a router, remove or disable the old hub; until then its nodes stay with it
- **Reconfigure** asks for the admin password when the router certificate changed, or when certificate verification or the pin is turned off
- One router can create at most 32 nodes, and 1000 trackers with "track all clients"; selected clients always get one
- Changed the version to 4.2.1 in `manifest.json` and `pyproject.toml`; the minimum Home Assistant version stays 2026.11

### Fixed

- Two nodes that report the same MAC address, two primary nodes, a malformed redirect, or a date or signal level out of range no longer break a refresh, setup or an entity
- A failed encryption key rotation is no longer recorded as done, and two rotations in a row keep every key that a saved entry may still need
- Reading the router certificate no longer waits up to 30 seconds for a router that does not close the connection

### Security

- Refused actions of users who are not administrators are written to the audit log, as `SECURITY.md` promised
- An action reaches only the router that owns the selected device, not another router that lists the same serial number
- A router can no longer take over the entities, nodes or tracked clients of another configured hub by claiming their serial number or MAC address; a refused hub serial number is audited
- Names and other text from the router are cleaned of control characters, HTML and Markdown before they reach names, states, events and the Activity card
- The stored password is no longer sent to a router with a new, not yet trusted certificate during **Reconfigure**
- The router address no longer appears in the traceback of a failed connection
- Adding a hub that is already configured, which updates its connection, is written to the audit log
- The release workflow installs the tool for the software bill of materials with locked hashes

## [4.2.0] - 2026-12-24

### Added

- **Mesh channel** diagnostic sensors with the Wi-Fi channel number of each radio of every node, read without an extra request to the router
- Action `ha_linksys_routers.find_channels`, for administrators only, with the option **Wait for new channels** and a timeout, so an automation continues or stops once the router has switched to the best channels
- Event `channels_selected` with the channels per node, the previous channels and whether they changed, also for a scan started in the Linksys app
- Channel numbers per node in the diagnostics download
- Tests for the channel sensors, the action and complete automations, and a hostile channel payload

### Changed

- The status refresh stays at its fast rate after a channel scan until the new channels are read
- Changed the version to 4.2.0 in `manifest.json` and `pyproject.toml`; the minimum Home Assistant version stays 2026.11

## [4.1.2] - 2026-12-23

### Added

- The integration categories **Routers & network** and **Network presence** in `manifest.json`, which the Marketplace catalog uses to describe the integration
- A test that every category is one Home Assistant knows and that the hassfest rules for the list are met

### Changed

- Test tooling is pinned to `pytest-homeassistant` 2026.12.3 (Home Assistant 2026.12.3) and `ruff` 0.17.8
- The manifest template in the implementation instructions contains the `categories` key
- Changed the version to 4.1.2 in `manifest.json` and `pyproject.toml`; the minimum Home Assistant version stays 2026.11

### Fixed

- The HACS validation warned that the manifest has no categories

## [4.1.1] - 2026-12-23

### Added

- A test that the pinned `pytest-homeassistant`, the installed plugin and the installed Home Assistant have the same version

### Changed

- The integration behaves as in 4.1.0; this version changes only the tests, their tooling and the documentation
- Test tooling is pinned to `pytest-homeassistant` 2026.12.2 (Home Assistant 2026.12.2), `ruff` 0.17.7 and `pylint` 4.2.0; the minimum Home Assistant version stays 2026.11
- Tests capture bus events with the plugin's `async_capture_events`, and diagnostics tests download the file through Home Assistant's diagnostics endpoint with `get_diagnostics_for_config_entry`
- The README describes the test plugin and how to install the test requirements
- Changed the version to 4.1.1 in `manifest.json` and `pyproject.toml`

### Removed

- The `enable_custom_integrations` wrapper fixtures, because the plugin enables custom integrations by default

## [4.1.0] - 2026-12-22

### Added

- Events `channel_scan_requested` and `speed_test_requested`, fired with the user who asked, so a scan or speed check started from Home Assistant is attributed in Activity like every other requested action
- The `node_removed` event and its Activity entry name the node instead of showing only its serial number
- Requirements REQ-CTL-09 to REQ-CTL-12 and Decision D-15 in the product requirements document
- `tests/test_event_delivery.py`, which runs real automations against the event entity, and a check that every event type has an Activity sentence and a label

### Changed

- After a restart is requested from Home Assistant, the status refresh runs every 5 seconds for 5 minutes without back-off, so a short restart is recorded and a returning router is noticed at once
- The README automations use the `event.received` trigger; the minimum Home Assistant version stays 2026.11
- Changed the version to 4.1.0 in `manifest.json` and `pyproject.toml`

### Fixed

- Automations with the `event.received` trigger never ran for an event found by the first refresh after an outage, such as `node_rebooted`, because the event was written while the entity was still unavailable
- Entities showed their previous state at the moment an event fired
- `mode_changed` did not reach the **Network events** entity, because the reload removed the entity first
- A speed check that ended without any result fired no event; it now fires `speed_test_failed`
- One refused firmware read showed every node as up to date, could end a firmware wait early and announced the same update again
- One failed WAN read made the integration forget the connected clients, so clients that joined or left around it were not reported
- A tracked client that had been home for longer than the consider-home time could be marked away at once instead of after that time
- README automation examples used entity ids that do not exist and a trigger that repeats the last event after every outage
- The CI test run failed because `habluetooth` was not pinned and version 10 no longer fits the Home Assistant test plugin; `requirements_test.txt` pins 7.2.1, the version Home Assistant 2026.12.0 uses

### Security

- `SECURITY.md` records exception EXC-07 for an advisory in `pillow` 13.0.0 (CVE-2026-137940), which Home Assistant pins, which has no fixed release and which this integration never uses

## [4.0.0] - 2026-12-17

### Changed

- The coordinator notifies entities only when the data changed; the consider-home window of presence trackers and the reboot grace period are timed instead of waiting for the next refresh
- The device registry is updated only when node details change, and client departure events look clients up by MAC address
- Performance (`perf`) and soak (`soak`) tests are registered and run in CI
- Hostile router answers (NaN, infinity, numbers too large for a float) are stored as JSON files in `tests/fixtures/payloads/` and replayed by a security test
- The pytest-asyncio fixture loop scope is set to `function` in `pyproject.toml`, which removes its deprecation warning
- The README lists the performance and soak suite and the version 4.0.0
- Changed the version to 4.0.0 in `manifest.json` and `pyproject.toml`; the major increment follows the removal of the child-node reboot through the node's own address

### Fixed

- A switch change (UPnP, DFS) or firmware check could be undone by a settings read that was already running
- Events found by the first refresh after an outage were delivered while the event entities were still unavailable
- A silent router was hidden as "busy" for 5 minutes after any action; this now applies only to a channel scan or speed check, and never after a reboot request
- Saving the options while a child node restarted removed that node from the included nodes for good
- Removing a device failed with an error while the hub entry was not loaded
- A firmware install now fires `firmware_update_requested` before the refresh that shows the install, and that refresh reads the firmware state
- A reboot wait no longer ends the fast refresh window of another action, and a reload ends pending waits at once instead of at their timeout
- Stale node devices are removed with the current device registry API instead of the one deprecated in Home Assistant 2026.12

### Security

- **Breaking:** A child node is no longer rebooted by sending the admin password to the address the router reports for it; credentials go only to the configured host, and a firmware without `core/Reboot2` reports the reboot as not supported
- Connection errors no longer carry the router's IP address and port, the `Server` header or a redirect's host: the cause is an error code (for example `ECONNREFUSED`), the HTTP status and media type, or the redirect scheme
- JNAP result codes and media types that are not plain identifiers are rejected, so router text never reaches logs, errors or repair messages
- NaN, infinity and out-of-range numbers from the router are mapped to unknown instead of breaking every refresh
- A damaged stored certificate pin fails closed and asks for reauthentication; a pin mismatch is raised without the chained library error
- The device serial is no longer part of the coordinator name written to the Home Assistant log or of the account-locked repair issue id (an issue of the old form is still cleared); reboot log lines name the node role, not the node name
- The TLS context used to read the router certificate is built once in the executor, not on the event loop

## [3.2.0] - 2026-12-14

### Added

- **Check for firmware update** and **Install firmware update** buttons on the main router, plus a `check_firmware` action, all restricted to Home Assistant administrators
- **UPnP** and **DFS** switches, created only when the router reports the setting, with a **DFS status** sensor and a **Firmware last checked** sensor
- Events `firmware_check_requested`, `firmware_check_completed`, `upnp_changed`, `dfs_changed`, `guest_wifi_changed` and `setting_change_requested`, shown in the device Activity card and usable in automations
- Requirements REQ-CTL-01 to REQ-CTL-08 (Epic E-14) in the product requirements document

### Changed

- A node that drops out of the router's device list, for example while it restarts, is now treated as offline and logged as such; its device is removed only after it has been absent for at least 15 minutes
- The slow data tier is re-read on the first successful refresh after an outage, so a router restart is reported promptly

### Fixed

- Device Activity stayed empty after an automated node restart because the node's device was deleted and re-created during the restart, which dropped its history
- Router restart events were delayed by up to 30 minutes after the router came back

## [3.1.3] - 2026-12-14

### Changed

- Test tooling is pinned to `pytest-homeassistant` 2026.12.0 (Home Assistant 2026.12.0, pytest 9.2.0), `pylint` 4.1.5 and `cyclonedx-bom` 9.0.2 in the release workflow
- `docs/instructions/technical.implementation.instructions.md` records the new pins and closes OPEN-01

### Fixed

- `test_reauth_wrong_password_then_success` now waits for the reload to finish, so it no longer leaves a lingering storage timer under Home Assistant 2026.12
- `config_flow.py` is back at 100 percent line coverage, with tests for the unreadable stored target and the `secret_unavailable` form error

### Security

- `SECURITY.md` records EXC-06: `pip-audit` reports four `orjson` 3.13.0 advisories that Home Assistant installs and that have no fixed release; the integration does not use `orjson`

## [3.1.2] - 2026-12-14

### Added

- `docs/rules/claude-rules-source-map.md`, which traces every rule in `.claude/rules/` to its project source document

### Changed

- `.claude/rules/release-and-versioning.md` no longer requires a release to publish as a pre-release for 7 days

### Fixed

- Stray backslash escapes and markdown-broken names in `.claude/rules/` (for example `**init**`, `snake*case` and `\*.key`) now read as written

## [3.1.1] - 2026-12-14

### Added

- Claude Code project rules in `.claude/rules/` (18 files) covering agent conduct, quality gates, release and versioning, and the coding, security, testing and CI areas of the project
- Git and pull request management instructions in `docs/instructions/git-and-pull-request-management.instructions.md`
- Claude Code section in the README describing `CLAUDE.md` and `.claude/rules/`

### Changed

- `CLAUDE.md` now links the technical requirements document by its correct path, adds the architecture and release check commands to the quality gates, and no longer carries the project-specific section at the end

## [3.1.0] - 2026-12-08

### Added

- Firmware install progress events for automations on every supported router: `firmware_update_requested` when an install is requested from Home Assistant and `firmware_update_started` when the router reports an install in progress; `node_firmware_updated` now fires only once the node runs the new version, is online and reports no install in progress, so it means "done and ready"
- `ha_linksys_routers.update_firmware` action (administrators only) and an **Install** button on the firmware update entities, using `nodes/firmwareupdate/UpdateFirmwareNow`; the router updates every node at once. The action option **Wait for completion** (with **Timeout**) finishes only once every node is updated and back online, so a notification step runs after the update
- **Allow firmware installs** option (off by default) in a new **Firmware** card of the integration options; installs are refused until it is on
- Install progress (`in_progress` and `update_percentage`) on the firmware update entities from the router's pending operation
- While an install runs, the refresh runs every 5 s and reads the firmware status each time
- Requirements REQ-MON-12 to REQ-MON-14 in the product requirements, an automation example in the README, and emulator and tests for the install, progress and events

### Changed

- Activity (logbook) messages use sentence case, for example "Restart requested" and "Channel scan completed" instead of "restart requested" and "channel scan completed"
- The **Node firmware updated** event label reads **Firmware update completed**

## [3.0.0] - 2026-12-07

### Added

- Support for the Linksys MAX-STREAM MR-series, verified read-only on an MR7350 (model number `MR73`, firmware 1.1.7): it uses the same JNAP setup, coordinator, nodes, events and buttons as the Velop MX-series
- Product family catalog in the domain layer (`velop_mx`, `max_stream_mr`, `unknown`) with marketing names, so the MR7350 hub device shows the model as "MR7350 MAX-STREAM AX1800" and a new entry is titled "Linksys MR7350 xxxx"
- WAN port link and LAN port link diagnostic sensors from `router/GetEthernetPortConnections`, one sensor per port as reported by the router
- Guest Wi-Fi and UPnP read-only diagnostic binary sensors from `guestnetwork/GetGuestRadioSettings` and `routerupnp/GetUPnPSettings`
- Capability gating: the new reads are sent only when `GetDeviceInfo` advertises the matching service, and an action the router rejects as unknown is not tried again
- `family`, Ethernet port and setting facts in the diagnostics download, still without identifying data
- Emulated MR7350 (single node, four LAN ports, uptime-only statistics) with domain, mapper, client and end-to-end tests
- Epic E-13 and requirements REQ-MR-01 to REQ-MR-11 in the product requirements

### Changed

- **Breaking:** the supported scope widens from the Velop MX-series to Linksys routers, so hub devices of recognised models show the catalog model name; entity unique IDs and stored data keep their format and need no migration
- Updated the README and product requirements to describe MR-series support and its differences from the MX-series

## [2.0.2] - 2026-12-07

### Changed

- Shortened the integration display name from `HA Linksys Routers` to `Linksys Routers` in `manifest.json` and `hacs.json`, so Home Assistant and HACS list it under the new name
- Updated the README, docstrings and product requirements to use the display name `Linksys Routers`

## [2.0.1] - 2026-12-07

### Changed

- Replaced the remaining "Velop" integration name with "Linksys" or "Linksys Routers" in user-facing text: setup and options forms, error messages, action descriptions, repair title, logbook entries, default hub and node names, README and SECURITY
- Renamed the `Velop*` classes to `Linksys*` and the `velop_client` module to `linksys_client`, with matching test changes
- Reworded the README, `pyproject.toml` and product requirements descriptions to cover Linksys routers, starting with the Velop MX-series

## [2.0.0] - 2026-12-07

### Changed

- **Breaking:** renamed the project to `ha-linksys-routers` so it can support other Linksys routers, such as the MR-series, alongside the Velop MX-series. The integration domain is now `ha_linksys_routers` and its friendly name is **HA Linksys Routers**
- **Breaking:** the domain change makes Home Assistant treat the integration as new. Remove the old **Linksys Velop** entry and add **HA Linksys Routers** again
- **Breaking:** the event bus is `ha_linksys_routers_event`, the actions are `ha_linksys_routers.*`, and the key file is `.storage/ha_linksys_routers.key`. Update automations and scripts that use the old names. Stored passwords cannot be decrypted with the new key, so Home Assistant asks for the router password again
- Repository, documentation, release workflow, `CLAUDE.md` and tests renamed to the new project name

## [1.6.1] - 2026-12-04

### Changed

- Bumped version to 1.6.1
- Updated `technical.implementation.instructions` documentation
- Updated `product.requirements.instructions` documentation
- Updated `README` documentation

### Removed

- Removed `docs/samples` directory

## [1.6.0] - 2026-12-03

### Changed

- **Velop options** lists the **Mesh nodes** card first, ahead of **Refresh** and **Clients**
- **Speed check download** and **Speed check upload** are renamed **Speed check bandwidth download** and **Speed check bandwidth upload**, so the device page, which sorts by name, shows them side by side; existing installs keep their entity IDs

### Added

- Tests for the options card order and for the adjacent bandwidth entities

## [1.5.0] - 2026-12-03

### Added

- Certificate pinning (trust on first use): with **Use SSL** on and **Verify SSL certificate** off, setup reads the certificate the router presents and pins its SHA-256 fingerprint; every later request, including the first sign-in, must present it, and a different certificate fails closed before the password is sent
- **Pin the router certificate** switch in setup and **Reconfigure** (on by default); **Reconfigure** pins the certificate now presented, **Reauthenticate** keeps the existing pin
- `certificate_changed` repair issue and audit record when the router presents a certificate other than the pinned one
- CycloneDX SBOM, the integration zip and a build provenance attestation attached to every release
- Pylint step in CI and a `quality_scale.yaml` self-assessment
- Tests for pinning, the certificate fetch, encrypted host and port, their migration and key rotation

### Changed

- Host and port are stored encrypted like the password (config entry minor version 3); existing entries are migrated on load, and key rotation and removal cover them
- The repair issue about unverified certificates is not raised for a pinned connection
- Diagnostics also redact the pinned fingerprint
- Validate workflow cancels superseded runs

## [1.4.0] - 2026-12-03

### Added

- Audit log: setup, reauthentication, reconfiguration, option changes, failed sign-in, reboot, channel scan, speed check, key rotation, refused access and a connection saved over plain HTTP or without certificate checks are written by the `custom_components.ha_linksys_routers.audit` logger with the outcome, the entry id and the Home Assistant user id, never a password, key or address
- `ha_linksys_routers.rotate_secret_key` action (administrators only) and an automatic yearly rotation of the password encryption key; every stored password is re-encrypted first and the previous key is removed after a day, so a crash cannot leave ciphertext without its key
- Repair issues for a hub reached over plain HTTP and for HTTPS without certificate verification
- Overall 30 second limit on the setup check of a hub
- One request at a time per hub, so a refresh, a reboot and a scan never interleave their sign-ins
- Tests for the administrator checks, audit records, key rotation and retirement, repair issues, request ordering, the bounded setup check and the layer import rules
- Exceptions register with owner and review date in `SECURITY.md`

### Changed

- **Breaking:** the **Reboot**, **Find channels** and **Check speed** buttons and the `refresh_now` action now refuse non-administrators; automations and scripts, which run without a user, are still allowed
- The key store holds a newest-first list of keys with the time of the last rotation; a store written by an earlier version is read as a one-key list
- The account locked repair issue is linked to its config entry and is removed with it
- Diagnostics also redact the port
- GitHub Actions are pinned to commit SHAs, and `pytest-cov` and `pip-audit` are pinned in `requirements_test.txt`
- Bump the integration version to 1.4.0 in the manifest, `pyproject.toml` and the README badge

### Security

- A non-administrator can no longer restart the mesh, start a channel scan or start a speed check by pressing a button entity, which bypassed the administrator-only `reboot_node` action

## [1.3.5] - 2026-12-02

### Added

- The reason a hub cannot be reached now ends the "Could not reach the router" message, in the Home Assistant log, the setup retry reason and the add-hub form log: the HTTP status and answering address of a proxy reply, a closed connection, a TLS error, the operating-system error of a refused connection, or the JNAP result code of a refused device list
- A redirect answer now names the target scheme and host, so a proxy rule such as HTTP to HTTPS can be recognised
- Tests for the repeat of a read, the writes that are never repeated, the named causes, the setup and refresh messages and a proxy error in the add-hub form

### Changed

- An HTTP 502, 503 or 504 answer, such as a reverse proxy sends when its idle connection to the router was closed, is now a reachability problem (`cannot_connect`) instead of an unsupported device
- Bump the integration version to 1.3.5 in the manifest, `pyproject.toml` and the README badge

### Fixed

- Every entity going unavailable after a single dropped connection or proxy gateway error: aiohttp repeats only idempotent methods and every JNAP call is a POST, so one stale connection behind a reverse proxy failed the whole refresh. A read is now repeated once at once; a reboot or other write is never repeated, and an authentication answer, a timeout or a refused connection is not repeated

## [1.3.4] - 2026-12-02

### Added

- The rejected-address warning now also names the address that answered and its `Server` header, so a reverse proxy sending its own error page (for example HTTP 502) can be told apart from the router

## [1.3.3] - 2026-12-02

### Added

- The add-hub form now logs the HTTP status and content type of an answer that is not JNAP ("The address did not answer like a Linksys Velop"), so the cause, such as a proxy returning HTTP 503, can be read from the Home Assistant log

## [1.3.2] - 2026-12-02

### Added

- A distinct **cannot resolve host** error for the setup retry reason, the coordinator and the add-hub form, shown when Home Assistant's DNS cannot resolve the configured host name

### Fixed

- A DNS failure in Home Assistant was reported as the generic "Could not reach the router", which hid the cause: a hub added by host name went unavailable whenever Home Assistant's DNS stopped resolving, even though the router answered normally

## [1.3.1] - 2026-12-01

### Added

- **Release** workflow: pushing a `vX.Y.Z` tag checks it against the manifest version and publishes a GitHub release whose notes come from the matching changelog section
- Tests that keep the manifest, `pyproject.toml`, README badge and changelog on one version and that the release workflow exists

### Fixed

- Updates never reaching Home Assistant: the repository had no GitHub release, so the Marketplace could not offer 1.3.0 and a commit-archive download failed with a 404. As a result an installation still ran the older code, without the **Availability** sensor, the lowercase **Internet status** states or the new **Activity** entries. Publish the 1.3.1 release, update and restart Home Assistant to receive them.

## [1.3.0] - 2026-12-01

### Added

- **Availability** sensor on every node, listed first among the sensors, with the states `online` and `offline` that follow the node's power state whether or not the internet works, so automations can trigger on it
- `wait_for_online` and `timeout` fields on the `reboot_node` action, so an automation can reboot nodes at a set time and continue (for example with a notification) only once they are back online
- Fast refresh without back-off while a rebooted node is awaited
- README guidance on the **Reboot node** action versus the **Reboot** button, and a sample automation that reboots nodes weekly and notifies when they return
- Tests for the Internet status states, the Availability sensor, the reboot wait, its timeout and its grace period

### Changed

- **Breaking:** the **Internet status** sensor is now an enum sensor with lowercase states `connected`, `connecting`, `disconnected` and `other`, shown as Connected, Connecting, Disconnected and Other; automations that compare against `Connected` must use `connected`
- Bump the integration version to 1.3.0 in the manifest, `pyproject.toml` and the README badge

### Fixed

- Automation editor offering only Unavailable and Unknown for the **Internet status** sensor, because its states were not declared

## [1.2.0] - 2026-11-30

### Added

- Home Assistant logbook platform, so the **Activity** card of every hub and node device lists mesh events as short sentences
- `node_reboot_requested` event, recorded with the requesting user when a reboot starts from a button or the `reboot_node` action
- `node_backhaul_changed` event, fired when a child node moves to another parent or link type
- `node_firmware_updated` event, fired when a node reports a new installed firmware version
- Tests for the Activity card read through the logbook websocket API, the event descriptions, the new events and each bug fix below

### Changed

- **Breaking:** the bus event `device_id` of node events (`node_online`, `node_offline`, `node_added`, `node_rebooted`, `firmware_update_available` and the new node events) is now the node's device instead of the hub's
- Index nodes and clients once per refresh instead of scanning them for every entity update
- Publish the new snapshot before events fire, so automations that react to an event read the data that caused it
- Bump the integration version to 1.2.0 in the manifest and in `pyproject.toml`
- Document the Activity card and the new events in the README

### Fixed

- Activity card showing "No activity found" for every node because the integration did not describe its events to the logbook
- A failed device list read removing every child node from Home Assistant after three refreshes
- A failed WAN status read reporting every tracked client as away
- A node that left the mesh and returned getting no entities until the next reload
- Saving the options while the client list was unavailable erasing the tracked clients
- A rejected admin password blocking the next reboot attempt for 60 seconds

## [1.1.0] - 2026-11-30

### Added

- Hub **Online since** diagnostic timestamp sensor, worked out from the router's `uptimeSeconds` and shown by Home Assistant as a relative time that moves through seconds, minutes, hours, days, weeks, months and years
- `node_rebooted` event, fired when the primary node's boot time moves later
- `wan_ip_changed` event, fired when the WAN or bridge IP address changes, with the new address in `detail`
- Boot time stabilization that ignores shifts under 2 minutes between refreshes
- Tests for the uptime mapping, boot time stabilization, the new events and the sensor

### Changed

- Read `uptimeSeconds` from `diagnostics/GetSystemStats` on the slow refresh
- Bump the integration version to 1.1.0
- Document the new sensor and events in the README

## [1.0.0] - 2026-11-27

First stable release.

### Added

- Re-entry of the admin password when **Reconfigure** changes the address, port or SSL setting
- Removal of the encryption key file when the last hub is removed
- Validation of the private IP address the hub reports for a node before the fallback reboot sends the admin password to it
- Dependabot updates for GitHub Actions and pip
- Tests for address validation, administrator-only actions, password handling, key removal and hostile JSON

### Changed

- Bump the integration version to 1.0.0
- Restrict the `ha_linksys_routers.reboot_node` action to Home Assistant administrators
- Updating an already configured hub from the setup form also stores the password that was just verified at the new address
- Check out repositories in CI without persisted credentials
- Rewrite SECURITY.md to describe how credentials are protected and the remaining accepted risks
- Update the README for the stable release

### Security

- Refuse host names that resolve to loopback through shorthand or numeric forms such as `127.1`, `2130706433` and `0x7f.1`, `*.localhost` names, IPv6 scope IDs and reserved addresses
- Stop a failed setup form from sending the entered password back to the browser
- Treat deeply nested JSON from a hub as an unsupported device instead of raising an unhandled error
- Ignore a stored encryption key that is empty or not a string instead of failing on it

## [0.5.1] - 2026-11-27

### Changed

- Use SSL and Verify SSL certificate are kept exactly as entered; the port no longer switches Use SSL on or off in the background
- Reword the Use SSL and port hints in the setup and reconfigure forms
- Rename the integration from Linksys Velop Local to Linksys Velop
- Bump the integration version to 0.5.1
- Update the README for the new Use SSL behaviour

### Removed

- Port-based Use SSL adjustment (port 80 forced SSL off, ports 443 and 8443 forced it on) added in 0.2.0

## [0.5.0] - 2026-11-27

### Added

- Separate **Network IPv4 address** and **Network IPv6 address** diagnostic sensors per node, replacing the combined IP address sensor; the IPv6 sensor exists only when the router reports an address
- Removal of the old combined IP address sensor from the entity registry when the integration loads
- Tests for parent node resolution, IPv6 mapping, firmware picture, sentence-case values, legacy sensor removal and entity name order

### Changed

- **Breaking:** Rename entities so the Home Assistant device page, which sorts by name, lists them as firmware first, then operating information, then addresses and results, with controls last: **Internet status**, **Mesh operating mode**, **Mesh nodes**, **Mesh CPU load**, **Mesh memory load**, **Mesh channel scan running**, **Mesh backhaul type/speed/signal**, **Mesh parent node**, **Network clients**, **Network events**, **Network client activity**, **Find channels** and **Check speed**; existing entity IDs are kept
- Show status values in sentence case (**Connected**, **Wired**, **Wireless**, **Success**) instead of the router's lowercase words
- Show the firmware entity with the standard icon instead of the integration's brand picture
- Bump the integration version to 0.5.0
- Update the README for the new entity names, address sensors and ordering

### Fixed

- Show the **Mesh parent node** of child nodes instead of Unknown: the router leaves the parent device empty, so the parent is now taken from the backhaul uplink address and falls back to the primary node for online children

## [0.4.0] - 2026-11-27

### Added

- **Scan channels** button on the hub that starts the router's Channel Finder over JNAP (`nodes/setup/StartAutoChannelSelection`)
- **Start speed check** button on the hub that runs the router's built-in speed check over JNAP (`healthcheck/RunHealthCheck`)
- **Channel scan running** and **Speed check running** diagnostic binary sensors on the hub
- Diagnostic sensors for the last speed check: download and upload (Mbps), ping (ms), last run time, and a disabled-by-default result (exit code)
- Hub events `channel_scan_started`, `channel_scan_completed`, `speed_test_started`, `speed_test_completed` and `speed_test_failed` on the **Events** entity and the `ha_linksys_routers_event` bus event; completed speed checks carry `download_mbps`, `upload_mbps` and `latency_ms`
- Tolerance for a router that stops answering during a scan or speed check: the last data is kept for up to 5 minutes instead of going unavailable
- Detection of runs started from the Linksys app, with the status refresh speeding up to 5 s while a scan or speed check runs
- Speed check and channel scan summary in the redacted diagnostics download
- Entities and buttons appear only when the firmware answers the matching JNAP actions
- Emulator support and tests for the new actions, mapping, events, buttons, sensors, failure paths and unsupported firmware

### Changed

- The fast refresh transaction also reads channel scan status, speed check status and recent speed check results
- Map the hub's already-running channel scan result to its own error, shown as a Home Assistant error when a button is pressed during a run
- Bump the integration version to 0.4.0
- Document the new controls, entities, events and automation examples in the README

## [0.3.0] - 2026-11-26

### Added

- **Client join and leave events** per mesh node: `client_joined` and `client_left` on a new per-node **Client activity** event entity and on the `ha_linksys_routers_event` bus event, with `node_name`, `node_serial`, `client_name` and `client_mac` (bus `device_id` is the node's device)
- **Client join and leave events** switch in the **Velop options** (Clients card), off by default because the events carry client identifiers
- Roaming detection: a client that moves between nodes fires `client_left` on the old node and `client_joined` on the new one
- Debounced client events: a change must be seen in two consecutive refreshes, nothing fires for clients present at startup, and client events pause in bridge mode instead of reporting a mass leave
- Per-node **Connected clients** sensor in bridge mode, counting each node's Wi-Fi clients from the router's per-node wireless connections (wired clients cannot be attributed to a node in bridge mode); the count is unknown when the router lacks that action
- Tests for client events (detector, entities, bus payload, option off, bridge mode), the options flow field, and per-node client count refreshing at the configured **Status refresh** interval

### Changed

- Per-node **Connected clients** count counts each client once, on the node of its first connection, matching the client list, and is no longer limited to router mode
- Rename the options card **Presence tracking** to **Clients**
- Bump the integration version to 0.3.0
- Document client events and the per-node client count in the README

## [0.2.0] - 2026-11-26

### Added

- **Verify SSL certificate** option under **Use SSL** in the setup and reconfigure forms, off by default so the router's self-signed certificate keeps working; turn it on when a proxy with a valid certificate is in front of the node
- Port-aware **Use SSL**: port 80 turns it off, ports 443 and 8443 turn it on, any other port keeps the chosen value
- Encrypted storage of the admin password with Fernet; the key lives in a separate private file (`.storage/ha_linksys_routers.key`) and the password is decrypted only when a client is built
- Config entry migration 1.1 to 1.2 that encrypts an existing plaintext password and adds `verify_ssl`
- Reauthentication prompt when the stored password cannot be decrypted, for example after the key file is lost
- Tests for encryption, migration, certificate verification, port-based SSL and `strings.json` parity with `translations/en.json`

### Changed

- **Use SSL** is on by default in the setup form
- Bump the integration version to 0.2.0
- Rewrite the README to the standard section layout and document the new SSL, certificate and password behaviour

### Security

- Reject IPv4-mapped IPv6 loopback and metadata addresses (for example `::ffff:127.0.0.1`) as hub hosts

## [0.1.0] - 2026-11-26

### Added

- First implementation: guided setup (host, port, SSL, admin password), node picker with areas, reconfigure, reauth and options flows.
- Hub and child-node devices, sensors, binary sensors, reboot buttons, firmware update entities, event entity and `ha_linksys_routers_event` bus event.
- `reboot_node` and `refresh_now` actions, redacted diagnostics, repair issue for locked admin accounts.
- Emulated JNAP router test harness (router mode, bridge mode, self-signed HTTPS, failure modes).

[Unreleased]: https://github.com/nt-home/ha-linksys-routers/compare/v4.2.6...HEAD
[4.2.6]: https://github.com/nt-home/ha-linksys-routers/compare/v4.2.5...v4.2.6
[4.2.5]: https://github.com/nt-home/ha-linksys-routers/compare/v4.2.4...v4.2.5
[4.2.4]: https://github.com/nt-home/ha-linksys-routers/compare/v4.2.3...v4.2.4
[4.2.3]: https://github.com/nt-home/ha-linksys-routers/compare/v4.2.2...v4.2.3
[4.2.2]: https://github.com/nt-home/ha-linksys-routers/compare/v4.2.1...v4.2.2
[4.2.1]: https://github.com/nt-home/ha-linksys-routers/compare/v4.2.0...v4.2.1
[4.2.0]: https://github.com/nt-home/ha-linksys-routers/compare/v4.1.2...v4.2.0
[4.1.2]: https://github.com/nt-home/ha-linksys-routers/compare/v4.1.1...v4.1.2
[4.1.1]: https://github.com/nt-home/ha-linksys-routers/compare/v4.1.0...v4.1.1
[4.1.0]: https://github.com/nt-home/ha-linksys-routers/compare/v4.0.0...v4.1.0
[4.0.0]: https://github.com/nt-home/ha-linksys-routers/compare/v3.2.0...v4.0.0
[3.2.0]: https://github.com/nt-home/ha-linksys-routers/compare/v3.1.3...v3.2.0
[3.1.3]: https://github.com/nt-home/ha-linksys-routers/compare/v3.1.2...v3.1.3
[3.1.2]: https://github.com/nt-home/ha-linksys-routers/compare/v3.1.1...v3.1.2
[3.1.1]: https://github.com/nt-home/ha-linksys-routers/compare/v3.1.0...v3.1.1
[3.0.0]: https://github.com/nt-home/ha-linksys-routers/compare/v2.0.2...v3.0.0
[2.0.2]: https://github.com/nt-home/ha-linksys-routers/compare/v2.0.1...v2.0.2
[2.0.1]: https://github.com/nt-home/ha-linksys-routers/compare/v2.0.0...v2.0.1
[2.0.0]: https://github.com/nt-home/ha-linksys-routers/compare/v1.6.1...v2.0.0
[1.6.1]: https://github.com/nt-home/ha-linksys-routers/compare/v1.6.0...v1.6.1
[1.6.0]: https://github.com/nt-home/ha-linksys-routers/compare/v1.5.0...v1.6.0
[1.5.0]: https://github.com/nt-home/ha-linksys-routers/compare/v1.4.0...v1.5.0
[1.4.0]: https://github.com/nt-home/ha-linksys-routers/compare/v1.3.5...v1.4.0
[1.3.5]: https://github.com/nt-home/ha-linksys-routers/compare/v1.3.4...v1.3.5
[1.3.4]: https://github.com/nt-home/ha-linksys-routers/compare/v1.3.3...v1.3.4
[1.3.3]: https://github.com/nt-home/ha-linksys-routers/compare/v1.3.2...v1.3.3
[1.3.2]: https://github.com/nt-home/ha-linksys-routers/compare/v1.3.1...v1.3.2
[1.3.1]: https://github.com/nt-home/ha-linksys-routers/compare/v1.3.0...v1.3.1
[1.3.0]: https://github.com/nt-home/ha-linksys-routers/compare/v1.2.0...v1.3.0
[1.2.0]: https://github.com/nt-home/ha-linksys-routers/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/nt-home/ha-linksys-routers/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/nt-home/ha-linksys-routers/compare/v0.5.1...v1.0.0
[0.5.1]: https://github.com/nt-home/ha-linksys-routers/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/nt-home/ha-linksys-routers/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/nt-home/ha-linksys-routers/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/nt-home/ha-linksys-routers/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/nt-home/ha-linksys-routers/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/nt-home/ha-linksys-routers/releases/tag/v0.1.0
