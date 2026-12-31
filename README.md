# HA Linksys Routers

![Language](https://img.shields.io/badge/language-Python-blue) ![Version](https://img.shields.io/badge/version-4.2.6-informational) ![License](https://img.shields.io/badge/license-MIT-green) ![Build](https://img.shields.io/github/actions/workflow/status/nt-home/ha-linksys-routers/ci.yml)

Local control of Linksys routers over the JNAP HTTP API: the Velop MX-series mesh (built for the MX2000 / Atlas 6, compatible with other MX models) and, from 3.0.0, the MAX-STREAM MR-series (verified on the MR7350 AX1800). No cloud. Not affiliated with Linksys.

## Table of Contents

- [Features](#features)
- [Prerequisites](#prerequisites)
- [Installation](#installation)
- [Configuration](#configuration)
- [API Reference](#api-reference)
- [Contributing](#contributing)
- [Tests](#tests)
- [License](#license)

## Features

- Guided setup: host or IP, port, admin password, **Use SSL** and **Verify SSL certificate**.
- **Use SSL** is on by default. The port never changes it: the values you enter are used as given. An empty port means 443 with SSL, or 80 without.
- **Verify SSL certificate** is off by default (the router uses a self-signed certificate); turn it on when a proxy with a valid certificate sits in front of the node. It only applies with **Use SSL**.
- **Pin the router certificate** (on by default, used with **Use SSL** on and **Verify SSL certificate** off): setup reads the certificate the router presents, remembers its SHA-256 fingerprint and refuses any other certificate afterwards, before the password is sent. After a router reset or certificate renewal a repair issue appears; run **Reconfigure** to pin the new certificate once you have confirmed the change. A child node answering for the primary during a reboot has its own certificate and is refused while a pin is set.
- The host, port and admin password are stored encrypted and decrypted only when a connection is built. A failed form never sends it back to the browser, and changing the address, port or SSL setting in **Reconfigure**, or trusting a different certificate, asks for the password again.
- **Key rotation**: the encryption key is replaced automatically once a year and on demand with the `rotate_secret_key` action; every stored host, port and password is re-encrypted and older keys are removed after a day.
- **Administrator-only changes**: the **Reboot**, **Find channels**, **Check speed**, firmware buttons and **UPnP** and **DFS channels** switches and every action refuse a non-administrator, and the refusal is audited, for actions as well as buttons. Automations and scripts, which run without a user, are allowed.
- **Several routers**: an action reaches only the router that owns the device. A router cannot take over the nodes or tracked clients of another configured hub by claiming their serial number or MAC address. After replacing a router, remove or disable the old hub so its nodes can move to the new one.
- **Untrusted router text**: names from the router are shortened and cleaned of control characters, HTML and Markdown before they appear in names, states, events and the Activity card.
- **Audit log**: setup, reauthentication, reconfiguration, option changes, failed sign-in, reboot, channel scan, speed check, key rotation and refused access are logged by `custom_components.ha_linksys_routers.audit` with the outcome and the Home Assistant user id, never a password, key or address.
- **Repairs** warn about a hub reached over plain HTTP or over HTTPS without certificate verification until the connection is changed.
- One request at a time is sent to the router, and the setup check gives up after 30 seconds, so a slow router is never hit by overlapping logins.
- Listed in the integration categories **Routers & network** and **Network presence** (`categories` in `manifest.json`).
- All mesh nodes (primary and children) are added; the hub device has the child nodes linked underneath it.
- Works in router and bridge mode (the hub-wide client total, client events and device trackers exist only in router mode).
- Reconfigure, re-authenticate and tune options: node names, areas, included nodes, refresh intervals, client join and leave events, presence tracking. The **Linksys options** form lists the **Mesh nodes** card first, then **Refresh**, then **Clients**.
- Per-node **Network clients** count, refreshed on the **Status refresh** interval from the **Linksys options**. In router mode it counts every client once, on the node it is connected to. In bridge mode the router does not say which node a wired client uses, so it counts only the Wi-Fi clients of each node (read from the router's per-node wireless connections).
- Optional **client joined / client left** events for each mesh node, for use in automations (off by default).
- **Find channels** button: starts the router's own Channel Finder (automatic channel selection) over JNAP, the same action the Linksys app uses. The scan can briefly interrupt Wi-Fi and took about 5 to 6 minutes on an MX2000, so start it when that is acceptable. In automations use the `find_channels` action, which can wait for the result.
- **Mesh channel** diagnostic sensors on every node: the Wi-Fi channel number each radio uses, for example 11 on 2.4 GHz and 44 on 5 GHz. They come from an answer the integration already reads, so they add no request. When the router leaves an online node out of that answer, the sensors show the channel other nodes hear it on, read from the router's neighbour scan with one extra request per refresh; that number can be older than a reported one. Without either, the sensors are `unknown`. A node with two radios on one band has a second sensor, **Mesh channel 5 GHz (2)**. During a scan the last channel is kept.
- `find_channels` action option **Wait for new channels** (with **Timeout**): the router searches for the best channels and switches to them, and the action finishes only once every online node reports its channels again. The next step then runs; at the timeout the action fails and the automation stops. The `channels_selected` event marks the same moment.
- **Check speed** button: runs the router's built-in internet speed check (the app's **Speed Check**) and shows the finished result as diagnostic sensors.
- Channel scan and speed check start and finish events for automations, including runs started from the Linksys app. While one runs, the status refresh speeds up to 5 s so its end is seen quickly. If the router stops answering while it works, Home Assistant keeps the last data for up to 5 minutes instead of marking entities unavailable.
- Each node shows **IPv4** and **IPv6** address sensors (the IPv6 one only when the router reports an address) and a **Mesh parent node** sensor. The router leaves the parent empty for mesh nodes, so the parent is worked out from the backhaul uplink address, falling back to the primary node.
- Hub **Online since** diagnostic sensor: a timestamp of when the primary node last started, worked out from the router's uptime (`uptimeSeconds` from `diagnostics/GetSystemStats`). Home Assistant shows it as a relative time ("2 days ago") that moves on its own through seconds, minutes, hours, days, weeks, months and years. The router reports uptime only for the primary node, so child nodes have no such sensor. The value is read on the slow refresh, and shifts under 2 minutes are ignored so it stays steady.
- **Node rebooted** and **WAN IP changed** events for automations, in addition to the node online/offline events.
- **Activity** card on every device page: each mesh event is also written to the Home Assistant logbook as a short sentence on the device it concerns (for example "Went offline" on the Office node, "Internet connection lost" on the hub; every message starts with a capital letter). Node events appear on the node, router-wide events on the hub. Every restart, firmware check or install, channel scan, speed check and setting change requested from Home Assistant is recorded with the user who asked.
- **Automatic firmware updates**: turn on **Allow firmware installs** in the **Firmware** card of the options, then use the `update_firmware` action or the **Install** button of a firmware entity. The router updates every node at once. Events `firmware_update_available`, `firmware_update_requested`, `firmware_update_started` and `node_firmware_updated` (done, node online and ready) drive automations on every supported router.
- **Node connection changed**, **Node firmware updated** and **Node restart requested** events, so a child node that moves to another parent or link type, installs new firmware or is restarted leaves a trace.
- **Check for firmware update** and **Install firmware update** buttons (hub), and the `check_firmware` action: the check asks the router to look for a release without installing anything (`UpdateFirmwareNow` with `onlyCheck`), then **Firmware last checked** (diagnostic timestamp per node) and the **Firmware** entity show the result, and a `firmware_check_completed` event reports it. The install button follows the same **Allow firmware installs** opt-in as the update entity and the `update_firmware` action.
- **UPnP** and **DFS channels** switches (hub, configuration category) on routers that advertise `routerupnp/RouterUPnP` or `wirelessap/DynamicFrequencySelection` and answer the read; nothing is created otherwise. UPnP is written together with the router's other two UPnP flags, read again just before, and refused when one is missing. A **DFS status** diagnostic sensor shows `enabled`, `disabled` or `unsupported` (the radio has no DFS). The actions come from the open-source Linksys app and are untested on live hardware, so a router that rejects one gets a clear error and nothing else changes.
- A node that restarts and leaves the router's device list counts as offline, and as online when it returns. It is removed from Home Assistant only after 15 minutes and 3 refreshes of absence, so its device and **Activity** entries survive a restart. After the hub itself was unreachable, the first refresh also reads the slow data, so a hub restart is logged when the hub returns. After a restart is requested from Home Assistant, the status refresh runs every 5 s for 5 minutes, so a short restart is seen as well.
- Status values (for example **Connected**, **Wired**, **Wireless**) are shown in sentence case in every entity.
- **Internet status** is an enum sensor with the states `connected`, `connecting`, `disconnected` and `other` (any value the router reports that is not one of the first three). Because the states are declared, the automation editor lists them in **State changed** triggers and conditions; a plain text sensor only offers **Unavailable** and **Unknown**. The raw state is lowercase (`connected`); Home Assistant shows it as **Connected**. Automations written against the old text value `Connected` must use `connected`.
- **Availability** sensor on every node (hub and children), listed first among the sensors: `online` when the node is switched on and reachable, `offline` when it is off or unplugged, whether or not it has internet. It updates on every refresh like **Internet status**, so it works as a state trigger. The primary node reads `offline` while Home Assistant cannot reach it; child nodes are reported by the primary, so they are unavailable until it returns.
- `reboot_node` action option **Wait for online** (with **Timeout**): the action finishes only once every selected node was seen offline and is online again, so a following step such as a notification runs after the restart. While it waits, the refresh runs every 5 s with no back-off.
- The firmware entity uses the standard icon, like the other entities.
- Entity names set their order on the device page, which sorts by name: **Firmware** and **Firmware version** first, then operating information (**Internet**, **Mesh ...**), then addresses and results (**Network ...**, **Speed check ...**, where **Speed check bandwidth download** and **Speed check bandwidth upload** sit side by side), and controls last (**Check speed**, **Find channels**, **Reboot**).
- Two refresh tiers: fast (default 60 s: WAN, nodes, backhaul, clients) and slow (default 30 min: firmware, statistics), with back-off while the router is unreachable.
- **MAX-STREAM MR-series support** (3.0.0, verified read-only on an MR7350, model number `MR73`): the hub is recognised as `max_stream_mr` from `GetDeviceInfo` and its device shows the model as **MR7350 MAX-STREAM AX1800**. A single router with no child nodes works like a one-node mesh, in router or bridge mode; an MR-series parent with child nodes uses the same node handling as the MX-series. Entity unique IDs and stored data keep their format, so no migration is needed.
- **WAN port link** and **LAN port 1 to N link** diagnostic sensors (enum: `no_link`, `10mbps`, `100mbps`, `1gbps`, `2_5gbps`, `5gbps`, `10gbps`, `other`) from `router/GetEthernetPortConnections`, refreshed on the fast interval. The number of LAN ports comes from the router's answer (four on the MR7350).
- **Guest Wi-Fi** and **UPnP** read-only diagnostic binary sensors (`guestnetwork/GetGuestRadioSettings`, `routerupnp/GetUPnPSettings`), refreshed on the slow interval. Guest Wi-Fi is never changed by the integration; UPnP can be switched (see the **UPnP** switch above).
- The MR7350 reports uptime only, so it has **Online since** but no CPU or memory load sensor. It has no LED night-mode or scheduled-reboot action, and its USB 3.0 storage (parent mode only) is not exposed yet because its JNAP actions are unconfirmed.
- The port, guest and UPnP reads are sent only when the router advertises the matching service in `GetDeviceInfo`; an action the router rejects as unknown is not tried again.

| Platform         | Entities                                                                                                                                                                                                                                                                                                                                                                                                                                                         |
| ---------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `sensor`         | Availability (every node), Internet status, WAN IP address (disabled), mesh operating mode, firmware version, mesh nodes, network clients (router mode); per node: Wi-Fi channel of each radio (reported by the router, or heard by another node), network clients (Wi-Fi only in bridge mode), IPv4 and IPv6 address, mesh backhaul type/speed, signal (disabled), mesh parent node; mesh CPU and memory load (disabled); hub diagnostics: online since, speed check bandwidth download, bandwidth upload, ping, last run and result (disabled); hub diagnostics from MR-series and other routers that advertise them: WAN port link, LAN port link (one per port) |
| `binary_sensor`  | Internet (hub), connectivity (each child node); hub diagnostics: mesh channel scan running, speed check running; hub diagnostics when reported: guest Wi-Fi, UPnP |
| `switch`         | UPnP and DFS channels (hub, configuration; only when the router reports them) |
| `button`         | Reboot (hub, and each child node when the router supports it); Check for firmware update, Install firmware update, Find channels and Check speed (hub)                                                                                                                                                                                                                                                                                                                                                                                            |
| `update`         | Firmware status per node, with progress; install is opt-in (see Update firmware)                                                                                                                                                                                                                                                                                                                                                                                                                             |
| `event`          | Hub events (including channel scan and speed check); per node client activity when client events are enabled (see API Reference)                                                                                                                                                                                                                                                                                                                                 |
| `device_tracker` | Only for clients you select in the options (or all, disabled by default)                                                                                                                                                                                                                                                                                                                                                                                         |

## Prerequisites

- Python >=3.14
- Home Assistant 2026.11 or later
- A Linksys router that answers JNAP as the primary node: Velop MX-series (for example MX2000) or MAX-STREAM MR-series (for example MR7350)
- pip (test and development tools only)

## Installation

Home Assistant 2026.11+: open **Settings → Marketplace → Add from link**, enter this repository, then select **Install**. Older versions: add it as a HACS custom repository with category _Integration_.

Updates reach Home Assistant only through a published GitHub release. Pushing a tag such as `v1.6.0` runs the **Release** workflow, which checks the tag against the manifest version and publishes the release with the matching `CHANGELOG.md` section as its notes, the integration zip, a CycloneDX SBOM and a build provenance attestation. After a release, open **Settings → Updates**, install the update and restart Home Assistant. The new entities (for example **Availability**) appear after the restart. A repository added from a link is checked for new releases every 48 hours.

For development, install the tooling:

```bash
pip install -r requirements_test.txt
```

## Configuration

Add the integration from **Settings → Devices & services**. Configuration files: `custom_components/ha_linksys_routers/manifest.json`, `custom_components/ha_linksys_routers/translations/en.json`.

- On an MR-series router the integration adapts to what the router reports: the CPU and memory load sensors, the port sensors and the guest Wi-Fi and UPnP sensors are created only when the router answers the matching JNAP actions. Port sensors are created at setup, so reload the integration after a firmware update that adds them.
- The channel scan and speed check entities appear only when the router firmware answers the matching JNAP actions (`nodes/setup/GetSelectedChannels`, `healthcheck/GetHealthCheckStatus`). Otherwise they are not created.
- Speed check values are shown in Mbps (the router reports kbit/s), as diagnostic entities of the hub device. The **Speed check result** sensor (the router's exit code) is disabled by default. Diagnostics downloads include the last result without identifying data.
- **Could not resolve the router's host name** means Home Assistant's own DNS failed, not the router. If you enter a host name (for example a reverse-proxy address), Home Assistant must be able to resolve it; check **Settings → System → Network → DNS servers** or enter the router's IP address instead.
- **Could not reach the router: …** ends with the cause, for example `HTTP 502 (text/html)` (a reverse proxy answered, not the router), `the server closed the connection`, `TLS error: SSLCertVerificationError` or an operating-system error code such as `ECONNREFUSED` for a refused connection. The cause never names an address, port or text chosen by the router or a proxy. The text appears in the Home Assistant log when the hub is lost, in the setup retry reason and in the add-hub form log. An answer of HTTP 502, 503 or 504, or a connection closed without an answer, is a reachability problem: reads are repeated once at once, so a proxy that closed its idle connection to the router does not make every entity unavailable. Writes such as a reboot are never repeated. A redirect (for example HTTP to HTTPS on the proxy) is not followed; the message names the target scheme (`redirects to an https address`), so fix the port and **Use SSL** to match.
- **Use SSL** off sends the admin password unencrypted over your network.
- With **Verify SSL certificate** off and pinning off, anyone who can impersonate the router can capture the password.
- The host, port and password are encrypted in the config entry; the keys are a separate private file, `.storage/ha_linksys_routers.key`. If that file is lost, Home Assistant asks for the password again. The file is deleted when the last hub is removed. Anyone who can read your whole `.storage` folder or a full backup can read both files, so protect disk and backups. See [SECURITY.md](SECURITY.md).
- Host names such as `localhost`, `127.1` or `*.localhost`, and loopback, link-local, multicast and reserved addresses, are refused. The admin password is only ever sent to the address you configured: a child node is rebooted through the primary node (`core/Reboot2`). A router offers that only from the `core/Core8` service on; an MX2000 on firmware 1.1.7.210469 stops at `Core7`. Without it, child nodes have no **Reboot** button and `reboot_node` fails for them with a message: unplug the node for 30 seconds instead.
- Client names, MACs and IPs are not exposed unless you enable presence tracking or client join and leave events; diagnostics are redacted.
- In **Linksys options**, open the **Clients** card and switch on **Client join and leave events**. The integration reloads and each node gets a **Network client activity** event entity. In bridge mode the router reports no clients, so none is created.

## API Reference

Home Assistant actions, all for Home Assistant administrators only: `ha_linksys_routers.reboot_node` (device target), `ha_linksys_routers.find_channels` (any device of the router; the router is asked once), `ha_linksys_routers.check_firmware` (any device of the router; the router is asked once), `ha_linksys_routers.refresh_now` and `ha_linksys_routers.rotate_secret_key` (replaces the encryption key and re-encrypts the stored passwords).

`reboot_node` fields: `device_id` (one or more nodes), `wait_for_online` (default off) and `timeout` (seconds, 30 to 1800, default 300; used only with `wait_for_online`). With `wait_for_online` the call fails with an error when a node is not back before the timeout.

`find_channels` fields: `device_id` (any device of one or more routers), `wait_for_channels` (default off) and `timeout` (seconds, 60 to 3600, default 900; used only with `wait_for_channels`). With `wait_for_channels` the call fails with an error when the new channels are not in use before the timeout. It also fails when the router is already scanning.

`update_firmware` fields: `device_id` (any device of the router), `wait_for_online` (default off, shown as **Wait for completion**) and `timeout` (seconds, 60 to 3600, default 1200). It fails unless **Allow firmware installs** is on, when no update is offered, or when an install already runs. With `wait_for_online` it finishes only once every node is up to date and back online. While an install runs, the refresh runs every 5 s.

### Update firmware and notify when done

```yaml
automation:
  - alias: Install router firmware and notify
    triggers:
      - trigger: event
        event_type: ha_linksys_routers_event
        event_data:
          type: firmware_update_available
    actions:
      - action: ha_linksys_routers.update_firmware
        data:
          device_id: "{{ trigger.event.data.device_id }}"
          wait_for_online: true
          timeout: 1800
      - action: notify.mobile_app_phone
        data:
          message: "Router firmware updated and the mesh is ready."
```

### Reboot node action or Reboot button

Both restart a node through the same command (a child node only when the router supports it), with the same 60 s repeat guard and the same **node_reboot_requested** event. Use:

- **Linksys Routers: Reboot node** (action) in automations and scripts. It reboots several nodes in one step and is the only one that can wait for the nodes to come back (**Wait for online**).
- **Press button** on the node's **Reboot** entity for a dashboard button or a single node you pick by entity. It returns as soon as the router accepts the command and cannot wait. Like the action, it works only for administrators.

Rebooting the primary node restarts the whole mesh.

### Find the best channels and continue when they are in use

```yaml
automation:
  - alias: Weekly Linksys channel search
    triggers:
      - trigger: time
        at: "04:00:00"
    conditions:
      - condition: time
        weekday: [sun]
    actions:
      - action: ha_linksys_routers.find_channels
        data:
          device_id: 0123456789abcdef0123456789abcdef
          wait_for_channels: true
          timeout: 900
      - action: notify.notify
        data:
          message: The Linksys nodes use their best channels
```

Without `wait_for_channels` the next step runs as soon as the router accepts the search. With it, a timeout stops the automation; add `continue_on_error: true` to continue anyway.

### Reboot at a set time and notify when the nodes are back

This works without extra helpers. The action waits until each node was seen offline and is online again (a node never seen offline counts after 2 minutes, as a fast restart can finish between two refreshes). `continue_on_error` lets the automation report a node that did not return.

```yaml
automation:
  - alias: Weekly Linksys reboot
    triggers:
      - trigger: time
        at: "00:00:00"
    conditions:
      - condition: time
        weekday: [sat]
    actions:
      - action: ha_linksys_routers.reboot_node
        continue_on_error: true
        data:
          device_id:
            - 0123456789abcdef0123456789abcdef # Be Ti Wifi Mesh Node
            - 123456789abcdef0123456789abcdef0 # Dining Primary Wifi Mesh Node
          wait_for_online: true
          timeout: 600
      - condition: state
        entity_id:
          - sensor.dining_primary_wifi_mesh_node_availability
          - sensor.be_ti_wifi_mesh_node_availability
        state: online
      - action: notify.notify
        data:
          message: Linksys nodes are back online after the weekly reboot
```

Choose the nodes in the action's **Node** field in the editor; the ids above are placeholders. To notify on failure as well, add a second step after the action with `condition: not` on the check above.

Without the option, use the **Availability** sensor: press **Reboot**, then `wait_for_trigger` on the node's **Availability** going to `offline` and then to `online`, each with a timeout. Waiting only for `online` can finish at once because the sensor has not yet changed.

The hub **Network events** entity and the bus event `ha_linksys_routers_event` fire for `wan_connected`, `wan_disconnected`, `node_online`, `node_offline`, `node_added`, `node_removed`, `firmware_update_available`, `mode_changed`, `authentication_failed`, `node_rebooted`, `wan_ip_changed`, `node_reboot_requested`, `node_backhaul_changed`, `firmware_update_requested`, `firmware_update_started`, `node_firmware_updated`, `firmware_check_requested`, `firmware_check_completed`, `setting_change_requested`, `upnp_changed`, `dfs_changed` and `guest_wifi_changed`. A transition must be seen in two consecutive refreshes, and nothing fires for the state at startup.

The same **Network events** entity and bus event also fire the router activity events below. Nothing fires for a run already in progress at startup.

| Event type               | When                                                   | Extra fields                                 |
| ------------------------ | ------------------------------------------------------ | -------------------------------------------- |
| `channel_scan_requested` | A scan was requested from the button or the `find_channels` action | none |
| `channel_scan_started`   | Channel Finder starts (from Home Assistant or the app) | none                                         |
| `channel_scan_completed` | Channel Finder finishes                                | none                                         |
| `channels_selected` | After a scan, every online node reports its channels again and they are the same on two refreshes in a row; also when the router kept the old channels | `detail` (channels per node, for example `Office 11, 44; Bedroom 6, 36`), `previous_channels` (same form) and `changed` (`true` or `false`); left out when the router reports no channels |
| `speed_test_requested`   | A speed check was requested from the button            | none                                         |
| `speed_test_started`     | A speed check starts                                   | none                                         |
| `speed_test_completed`   | A speed check finishes with a result                   | `download_mbps`, `upload_mbps`, `latency_ms` |
| `speed_test_failed`      | A speed check ends without a result                    | `detail` (the router's exit code, if any)    |

| Event type              | When                                                                             | Extra fields                                                           |
| ----------------------- | -------------------------------------------------------------------------------- | ---------------------------------------------------------------------- |
| `node_rebooted`         | The primary node restarted (its boot time moved later, seen on the slow refresh) | `node_name`, `node_serial`, `detail` (new boot time)                   |
| `wan_ip_changed`        | The WAN (or bridge) IP address changed                                           | `detail` (the new address)                                             |
| `node_reboot_requested` | A reboot was requested from a button or the `reboot_node` action                 | `node_name`, `node_serial`                                             |
| `node_backhaul_changed` | A child node moved to another parent or link type (seen on two refreshes)        | `node_name`, `node_serial`, `connection_type`, `parent_name`           |
| `firmware_update_requested` | An install was requested from the `update_firmware` action or the Install button | none |
| `firmware_update_started` | The router reports an install in progress | `node_name`, `node_serial`, `detail` (offered version) |
| `node_firmware_updated` | A node runs a new version, is online and reports no install in progress (done and ready) | `node_name`, `node_serial`, `detail` (new version), `previous_version` |

| Event type                  | When                                                                                                   | Extra fields                                       |
| --------------------------- | ------------------------------------------------------------------------------------------------------ | -------------------------------------------------- |
| `firmware_check_requested`  | A check was requested from the button or the `check_firmware` action                                   | none                                               |
| `firmware_check_completed`  | The router stamped a finished check (from Home Assistant, the app or its own schedule)                 | `update_available`, `detail` (offered version)     |
| `setting_change_requested`  | A UPnP or DFS switch was changed from Home Assistant                                                   | `setting` (`upnp` or `dfs`), `detail`              |
| `upnp_changed`              | UPnP was switched on or off, from anywhere                                                             | `detail` (`enabled` or `disabled`)                 |
| `dfs_changed`               | DFS channels were switched on or off, from anywhere                                                    | `detail` (`enabled` or `disabled`)                 |
| `guest_wifi_changed`        | Guest Wi-Fi was switched on or off, from anywhere (read only here)                                     | `detail` (`enabled` or `disabled`)                 |

The bus event's `device_id` is the device the event concerns: the node for node events and client events, the hub for router-wide events. The logbook (Activity card) lists the bus events by that `device_id`.

In automations, use the **Event received** trigger (`event.received`) on the event entities, as in the examples below. A plain `state` trigger also runs when the entity comes back from **Unavailable**, which repeats the last event after every outage. Entity ids start with the name of your own node.

Pressing a button while the same activity runs, or on firmware without the feature, raises an error in Home Assistant instead of starting it.

Example: notify with the result of every speed check:

```yaml
automation:
  - alias: Report Linksys speed check
    triggers:
      - trigger: event.received
        target:
          entity_id: event.living_room_network_events
        options:
          event_type: speed_test_completed
    actions:
      - action: notify.notify
        data:
          message: >
            Speed check: {{ trigger.to_state.attributes.download_mbps }} Mbps down,
            {{ trigger.to_state.attributes.upload_mbps }} Mbps up,
            {{ trigger.to_state.attributes.latency_ms }} ms ping
```

Example: notify when the router restarts:

```yaml
automation:
  - alias: Linksys restarted
    triggers:
      - trigger: event.received
        target:
          entity_id: event.living_room_network_events
        options:
          event_type: node_rebooted
    actions:
      - action: notify.notify
        data:
          message: "{{ trigger.to_state.attributes.node_name }} restarted"
```

Example: run a speed check every night at 03:00:

```yaml
automation:
  - alias: Nightly Linksys speed check
    triggers:
      - trigger: time
        at: "03:00:00"
    actions:
      - action: button.press
        target:
          entity_id: button.living_room_check_speed
```

With **Client join and leave events** enabled, each node's **Network client activity** entity and the same bus event also fire `client_joined` and `client_left` with `node_name`, `node_serial`, `client_name` and `client_mac`. The bus event's `device_id` is the node's device. A client that roams fires `client_left` on the old node and `client_joined` on the new one. Clients already connected at startup raise nothing. Events are checked on the **Status refresh** interval.

Example: notify when a device joins the Office node:

```yaml
automation:
  - alias: Device joined Office node
    triggers:
      - trigger: event.received
        target:
          entity_id: event.office_network_client_activity
        options:
          event_type: client_joined
    actions:
      - action: notify.notify
        data:
          message: "{{ trigger.to_state.attributes.client_name }} joined the Office node"
```

Example: reboot the hub when the internet has been down for 5 minutes, at most every 30 minutes:

```yaml
automation:
  - alias: Reboot Linksys router after prolonged WAN loss
    triggers:
      - trigger: state
        entity_id: binary_sensor.living_room_internet
        to: "off"
        for: "00:05:00"
    conditions:
      - condition: template
        value_template: >
          {{ (now() - this.attributes.last_triggered | default(as_datetime('1970-01-01'), true)).total_seconds() > 1800 }}
    actions:
      - action: button.press
        target:
          entity_id: button.living_room_reboot
```

## Contributing

Contributions are welcome. Fork the [repository](https://github.com/nt-home/ha-linksys-routers), create a branch, make your changes, and open a pull request.

## Coding agents

The repository includes project instructions for coding agents. `AGENTS.md` at the root lists the project structure, the check commands and the security rules, and points to the requirement documents in `docs/`, and `.claude/rules/` holds the Claude Code rules for agent conduct, quality gates, release and versioning, and the coding, security, testing and CI areas. `.claude/settings.json` makes Claude Code ask before a push, tag or release and blocks it from reading key and `.env` files. Claude Code reads `AGENTS.md` by itself from version 2.1.277.

## Tests

The tests use [`pytest-homeassistant`](https://pypi.org/project/pytest-homeassistant/), the official Home Assistant test plugin, released with every Home Assistant version. `requirements_test.txt` pins it to the Home Assistant version the tests run against. The plugin loads by itself and enables custom integrations, so tests request fixtures such as `hass` by name. Do not install `pytest-homeassistant-custom-component` next to it: the two supply overlapping fixtures.

Run the linters, type check and test suite against an emulated JNAP router (`tests/emulator/server.py`):

```bash
pip install -r requirements_test.txt
ruff check . && ruff format --check . && mypy custom_components && pytest
```

Run the performance and soak checks (refresh time and memory growth against the emulator) separately:

```bash
pytest -m "perf or soak" --no-cov
```

The suite covers the domain, infrastructure and application layers (including an import-rule test for the layers), the config flow, password encryption, key rotation and removal, address validation, administrator-only actions and buttons, audit records, repair issues, request ordering, certificate verification, certificate pinning, encrypted host and port, hostile router answers replayed from `tests/fixtures/payloads/`, and the platforms.

## License

This project is licensed under the [MIT](LICENSE) License.
