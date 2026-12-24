# Security policy

## Reporting a vulnerability

Please report vulnerabilities privately through GitHub **Security → Report a vulnerability** on this repository. Do not open a public issue with exploit details.

Target response times: critical 7 days, high 30 days, medium 90 days.

## How credentials are protected

- The router admin password is encrypted (Fernet: AES with HMAC-SHA256) before it is saved in the config entry. The key is kept in a separate private Home Assistant store (`.storage/ha_linksys_routers.key`, mode 0600) and is deleted when the last hub is removed.
- **Key rotation.** The key list is newest first. A key older than 365 days is replaced automatically at setup, and an administrator can rotate it at any time with the `ha_linksys_routers.rotate_secret_key` action (for example after a suspected compromise). Every stored password is re-encrypted first; the previous key stays in the store for one day, because Home Assistant writes config entries to disk with a delay, and is then removed once every entry opens with the new key alone.
- The password is decrypted only to build the client and is never logged, shown in diagnostics, or sent back to the browser by a failed form.
- Changing the address, port or SSL setting in **Reconfigure** requires entering the password again, so a stored password is never sent to a new address unprompted.
- Every state-changing operation is restricted to Home Assistant administrators: the `reboot_node`, `find_channels`, `refresh_now` and `rotate_secret_key` actions, and the **Reboot**, **Find channels** and **Check speed** buttons (a refused press is audited). Calls without a user, such as automations and scripts, are allowed.
- **Audit log.** Security-relevant events (setup, reauthentication, reconfiguration, option changes, failed authentication, reboot, channel scan, speed check, key rotation, access denied, and a connection saved over plain HTTP or without certificate checks) are written by the `custom_components.ha_linksys_routers.audit` logger as `audit event=… outcome=… entry=… [user=<Home Assistant user id>]`. They never contain a password, key, host or address. Home Assistant keeps the log in `home-assistant.log`; its retention is set by the host.
- **Repair issues.** A hub reached over plain HTTP, or over HTTPS with certificate verification off, shows a warning under Settings → Repairs until the connection is changed.
- Only one request is in flight per hub, and the whole setup check is bounded to 30 seconds, so a slow router cannot be hit by overlapping logins.
- Addresses are validated: loopback, link-local, multicast, reserved and shorthand forms such as `127.1` are refused. Credentials are sent only to the configured host, never to an address reported by the hub, so a child node is rebooted only through the primary node.

## Supported versions

Only the latest release receives security fixes.

## Known, accepted deviations

The accepted deviations from the workspace security requirements are listed in `docs/requirements/product.requirements.instructions.md` (DEV-01 to DEV-08). The user-visible ones:

- **The router certificate is not verified by default** (self-signed certificates must work). Anyone able to impersonate the router on your LAN can capture the admin password. Use a trusted network, or turn on **Verify SSL certificate** when the router sits behind a trusted certificate. With **Pin the router certificate** on (the default) setup remembers the certificate fingerprint and every later request must present it, so an impersonator is refused before the password is sent.
- **With "Use SSL" off, the admin password is sent unencrypted** (HTTP, as the Linksys app does). Turn SSL on if your firmware supports it.
- **The encryption key lives next to the ciphertext** in Home Assistant's `.storage` folder and in its backups, because Home Assistant offers integrations no keyring. Encryption therefore protects against casual exposure of `core.config_entries`, not against someone holding the whole `.storage` folder. Protect disk access and backups.

## Exceptions register

| ID     | Requirement                        | Exception                                                                                                                                                           | Compensation                                                                                                                                                                                                              | Owner    | Review by  |
| ------ | ---------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -------- | ---------- |
| EXC-01 | SR-009 wipe secrets from memory    | Python cannot overwrite a string. The transport keeps the `Authorization` header for as long as the hub entry is loaded.                                            | The password is decrypted only at setup, never logged and never put in a representation.                                                                                                                                  | @nt-home | 2027-12-01 |
| EXC-02 | SR-002 TLS 1.3 only, verified peer | The router speaks its own TLS version with a self-signed certificate, so certificate verification is off by default (DEV-01) and plain HTTP can be chosen (DEV-03). | A repair issue and an audit record for each such connection; **Verify SSL certificate** is available when a proxy presents a valid certificate, and a pinned certificate (trust on first use) protects the default setup. | @nt-home | 2027-12-01 |
| EXC-03 | SR-001 encrypt all sensitive data  | Closed in 1.5.0: host, port and password are stored encrypted. The certificate fingerprint and the SSL switches are public values and stay plain.                   | Host, port and fingerprint are redacted in diagnostics and never logged.                                                                                                                                                  | @nt-home | 2027-12-01 |
| EXC-04 | SR-001 keys apart from data        | The key store sits in the same `.storage` folder as the entries and in the same backups.                                                                            | Private (0600) store, rotation, and a key that is destroyed with the last hub.                                                                                                                                            | @nt-home | 2027-12-01 |
| EXC-05 | SR-013 least privilege per user    | Home Assistant offers no per-entity permission, so `button.press` is checked in the integration.                                                                    | Admin check and audit record on every state-changing button.                                                                                                                                                              | @nt-home | 2027-12-01 |
| EXC-06 | pip-audit reports no open advisory | `orjson` 3.13.0, installed by Home Assistant (not by this integration), has four advisories (PYSEC-2026-4403 to PYSEC-2026-4406) and 3.13.0 is the latest release with no fixed version. | The integration never imports `orjson`; it parses device JSON with the standard library under a 2 MiB body limit. Re-run `pip-audit` at each Home Assistant upgrade. | @nt-home | 2027-01-15 |
| EXC-07 | pip-audit reports no open advisory | `pillow` 13.0.0, pinned by Home Assistant (not by this integration), has one advisory (CVE-2026-137940, a crash in `ImageMath` on a crafted image) and 13.0.0 is the latest release with no fixed version. | The integration and its tests never import `pillow` and process no images. Re-run `pip-audit` at each Home Assistant upgrade. | @nt-home | 2027-01-15 |
