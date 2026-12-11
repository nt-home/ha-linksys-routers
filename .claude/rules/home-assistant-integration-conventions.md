---
paths:
  - "custom_components/**/*"
---

# Home Assistant Integration Conventions

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Layout

- Runtime files MUST live only in `custom_components/{DOMAIN}/`, and one repository MUST hold one integration.
- `custom_components/` MUST NOT contain an `__init__.py` file.
- Each package under the integration MUST have a one-line module docstring in its `__init__.py`.
- Constants, including `PLATFORMS`, MUST live in `const.py`.

## Configuration

- Configuration MUST be done through the UI config flow and MUST NOT use YAML or environment variables.
- `CONFIG_SCHEMA` MUST be `cv.config_entry_only_config_schema(DOMAIN)`.
- The unique id MUST come from the device serial, followed by `_abort_if_unique_id_configured()`.
- Reauthentication and reconfiguration MUST verify the same device with `_abort_if_unique_id_mismatch()`.
- A stored secret MUST NOT be sent to a new address without prompting for it again.
- Submitted secrets MUST NOT be echoed back into a form.
- The options flow MUST subclass `OptionsFlowWithReload`, and the scan interval MUST stay inside `MIN_SCAN_INTERVAL` and `MAX_SCAN_INTERVAL`.

## Setup and Lifecycle

- The coordinator MUST be stored in `entry.runtime_data`, typed by an alias of the form `type XConfigEntry = ConfigEntry[XCoordinator]`.
- The coordinator MUST be created with `config_entry=entry` and `always_update=False`.
- Actions MUST be registered once from `async_setup` and not from `async_setup_entry`.
- `async_migrate_entry` MUST be idempotent and MUST return False for a future major version.
- A migration MUST raise the minor version for an additive change and the major version for a breaking change, and every migration MUST be tested from an old-version entry.
- Names of actions, entity unique ids, and issue ids MUST NOT change within a major version.

## Entities

- Entities MUST set `has_entity_name`, MUST use `unique_id` of the form `f"{serial}_{key}"`, MUST use a `translation_key`, and MUST share one `DeviceInfo`.
- `available` MUST combine the coordinator state with `super().available` and MUST NOT rely on `coordinator.data` alone.

## Translations and Metadata

- User-facing text MUST live in `strings.json`, and `translations/en.json` MUST be an identical copy.
- Strings MUST be written in full without `[%key:...%]` references, MUST use lowercase snake_case keys, and MUST NOT contain URLs or HTML.
- Every config-flow field MUST have a `data_description`, and every raised translation key MUST have text.
- `manifest.json` keys MUST be sorted with `domain` first and `name` second, and `version` MUST equal the release version.
- `quality_scale.yaml` MUST mark every rule `done` or `exempt` with a specific reason, and the manifest `quality_scale` key MUST be added only after hassfest passes.
- `hacs.json` MUST be valid and `brand/icon.png` MUST exist.
- Home Assistant APIs, quality-scale rules, and manifest keys MUST be checked against the current official documentation at contributors.home-assistant.io before use.

## Sources

- The layout and lifecycle rows come from the implementation instructions, Repository structure, IU-01, IU-09, IU-10, IU-11, and IU-12.
- The coordinator rows come from IU-06, and the contract rows come from the implementation instructions, Interfaces.
- The configuration rows come from the layer requirements, Boundaries, and the technical requirements, API Design.
