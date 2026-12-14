---
paths:
  - "custom_components/**/*.py"
---

# Input Validation Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to every Python file of the integration package that receives input.

## Boundary Validation

- Every input MUST be validated at the boundary with explicit schemas or allow-lists and anything not explicitly accepted MUST be rejected.
- Host and port MUST be collected only through validated config flow fields, which is the control against server-side request forgery.
- domain/validation.py MUST reject empty hosts, localhost, numeric or hex last labels, and loopback, unspecified, multicast, link-local and reserved addresses.
- A port MUST be an integer from 1 to 65535 and a boolean value MUST be rejected.
- Host and port MUST be validated before any adapter is built.
- Action parameters MUST be validated against domain rules before execution.

## Hostile Device Payloads

- Device payloads MUST be treated as hostile with bounded size, type and range checks and only known fields mapped into the domain.
- Device data MUST NOT reach eval, exec or any other dynamic code execution and shell commands MUST NOT be constructed.
- Entity states MUST be formatted from typed values and MUST NOT interpolate raw device strings or emit markup.
- Credentials MUST be sent only to the validated host of the entry, never to a host taken from a device response, with redirects disabled.
- URLs MUST NOT be hard-coded in integration code.

## Enforcement

- The security-marked hostile payload tests and the SEC-CHECK greps enforce this file, and it only explains the intent.

## Sources

- coding.instructions.md
- technical.requirements.instructions.md
- technical.implementation.instructions.md
