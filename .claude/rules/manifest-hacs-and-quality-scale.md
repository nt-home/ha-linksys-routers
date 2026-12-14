---
paths:
  - "custom_components/*/manifest.json"
  - "hacs.json"
  - "custom_components/*/quality_scale.yaml"
  - "custom_components/*/services.yaml"
---

# Manifest, HACS and Quality Scale Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to the contract files of the integration.

## Manifest

- manifest.json MUST contain the keys domain, name, codeowners, config_flow, documentation, integration_type, iot_class, issue_tracker, requirements and version.
- manifest.json keys MUST be ordered with domain, then name, then the remaining keys alphabetically, which hassfest checks.
- manifest.json MUST NOT list in requirements a package that Home Assistant already ships, and the device library MUST be pinned exactly.
- manifest.json MUST set iot_class to local_polling and integration_type to device unless the product requirements state otherwise.
- The manifest version MUST equal the release version.
- The manifest quality_scale key MUST be added only after hassfest passes for the claimed tier.

## HACS and Quality Scale

- hacs.json MUST set name, the minimum homeassistant version, zip_release as true and filename as the domain zip.
- The integration folder MUST contain brand/icon.png.
- quality_scale.yaml MUST mark every rule done or exempt with a specific reason and MUST use exact published rule names.

## Contract Files

- Contract files manifest.json, strings.json, services.yaml and quality_scale.yaml MUST change in the same pull request as the code.
- Action names in services.yaml MUST equal the names registered in services.py.

## Enforcement

- hassfest and HACS validation in CI enforce this file and Claude MUST record them as unchecked when they were not run locally.

## Sources

- technical.implementation.instructions.md
