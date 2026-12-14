---
paths:
  - "custom_components/**/*"
---

# Home Assistant Integration Structure Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to every file under the integration package.

## Layout and Build Order

- One integration MUST live in one repository under custom_components/DOMAIN/ with all runtime files inside that folder.
- New files MUST use the paths of the repository tree in the implementation instructions.
- Each layer directory MUST contain an **init**.py and custom_components/**init**.py MUST NOT exist.
- Units MUST be built in the order IU-01 to IU-15 and the next unit MUST NOT start until the check of the current unit passes.

## Config Flow and Entries

- The integration MUST be configured only through the UI config flow, with no YAML configuration.
- The config flow MUST validate and connection-test input before it creates a config entry.
- The config flow MUST support the user, reconfigure and reauth steps.
- One config entry MUST represent exactly one device.
- A breaking change to stored configuration MUST add an async_migrate_entry step covered by a test from an old-version entry.
- MINOR_VERSION MUST be raised for an additive change and VERSION only for a breaking change.

## Entities

- Entities MUST expose only declared state and attributes and MUST NOT pass raw device payloads through.
- Entities MUST show unavailable on repeated failure instead of stale values and MUST recover on the next success.
- Entity availability MUST combine super().available and MUST NOT rely on coordinator.data alone.
- PARALLEL_UPDATES MUST be 0 for read-only platforms and a small value for command platforms.

## Enforcement

- hassfest and the HACS validation action enforce the integration structure in CI, and this file only explains the intent.

## Sources

- technical.implementation.instructions.md
- layer.architecture.requirements.instructions.md
- technical.requirements.instructions.md
- coding.instructions.md
