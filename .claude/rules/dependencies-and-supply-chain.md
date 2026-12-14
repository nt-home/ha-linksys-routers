---
paths:
  - "custom_components/*/manifest.json"
  - "requirements_test.txt"
  - "pyproject.toml"
  - ".github/dependabot.yml"
---

# Dependencies and Supply Chain Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to dependency declarations and their update configuration.

## Pinning and Assessment

- Every third-party dependency MUST be pinned to an exact version.
- The device library licence, advisories, maintainer activity and download integrity MUST be assessed before first release and on each upgrade.
- A Python dependency beyond the host-managed ones and the device library MUST NOT be added without that assessment.
- requirements_test.txt MUST pin test tooling exactly and pytest-homeassistant MUST equal the Home Assistant version in use.
- Protocol code MUST stay in the external device library and MUST NOT be added to the integration.
- Each native or memory-unsafe component MUST be recorded with an owner and a compensating control.

## Upgrades and Audit

- One dependency upgrade MUST be made per pull request and each MUST pass the full gate set.
- pip-audit and pip-audit -r runtime-requirements.txt MUST report no open advisory or a recorded exception.
- A relevant high-severity advisory MUST block a release.
- A CycloneDX SBOM MUST be generated for every release.
- The stack baseline MAY be replaced only by updating the document table in the same change and re-running every gate.

## Enforcement

- Dependabot, pip-audit in CI and the release gate enforce this file, and it only explains the intent.

## Sources

- coding.instructions.md
- technical.requirements.instructions.md
- security.architecture.requirements.instructions.md
- technical.implementation.instructions.md
