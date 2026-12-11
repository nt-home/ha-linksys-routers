---
paths:
  - "custom_components/**/*.py"
---

# Input Validation and Untrusted Data

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Validation at the Boundary

- Every input MUST be validated at the boundary with explicit schemas and allow-lists, and anything not explicitly allowed MUST be rejected (CI-060).
- Config-flow fields MUST use platform schemas with explicit types and size limits.
- Config-flow input MUST be validated and connection-tested before the config entry is created, and unvalidated input MUST NOT be persisted.
- Action and service parameters MUST be validated against domain rules before they become a domain use case.
- Invalid input MUST NOT reach the infrastructure layer.
- `validate_host` MUST reject empty or malformed values, `localhost`, `*.localhost`, numeric or hexadecimal last labels, and loopback, unspecified, multicast, link-local, and reserved addresses.
- `validate_port` MUST reject booleans and non-integers and MUST accept only 1 to 65535.

## Device Payloads

- Device payloads MUST be treated as hostile, their size MUST be bounded, and the mapper MUST map only known fields (CI-065).
- Code MUST NOT use `eval`, `exec`, `pickle`, or dynamic code on any device-supplied value.
- Code MUST NOT build shell commands and MUST NOT emit markup.
- Raw device strings MUST NOT be interpolated into output, and output MUST come from translated templates (CI-067).
- A payload that breaks the mapper MUST be added to `tests/fixtures/payloads/` and the mapper MUST be tightened.

## Network and Files

- Credentials MUST be sent only to the validated host and MUST NOT be sent to a host taken from a device response.
- Credentialed requests MUST disable redirects.
- Outbound requests MUST go only to the configured device, and a URL literal MUST NOT appear in integration code (SR-015).
- File access MUST use the platform `Store` helper and MUST NOT call `open(` in integration code (SR-014).

## Authorisation

- Every action that changes state MUST call `async_require_admin()` first, because platform button presses are open to any signed-in user.
- A refused call MUST raise `Unauthorized` and MUST write an audit record.
- Services MUST be registered with `async_register_admin_service`.
- Repeat state-changing calls inside the cooldown window SHOULD be ignored.

## Enforcement

- The static check commands named in `quality-gates-and-definition-of-done.md` and the `security` test marker are the enforcing controls for the `open(`, URL literal, and secret rows.

## Sources

- The validation rows come from the coding instructions CI-060, CI-065, and CI-067 and from the implementation instructions IU-02, IU-04, and the Client rules.
- The authorisation rows come from the implementation instructions IU-07 and IU-11 and the security requirements SR-017 and SR-018.
- The network and file rows come from the security requirements SR-014 and SR-015.
