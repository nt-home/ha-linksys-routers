---
paths:
  - "pyproject.toml"
  - "requirements_test.txt"
  - "custom_components/**/manifest.json"
  - ".github/**/*.yml"
---

# Dependencies and Supply Chain

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Pinning

- Every third-party dependency MUST be pinned to an exact version (CI-066).
- The device library MUST be pinned exactly in the manifest `requirements`, and `cryptography` MUST NOT be listed there because Home Assistant ships it.
- The pins in `requirements_test.txt` MUST match the Tools table in the implementation instructions, and `pytest-homeassistant` MUST equal the Home Assistant version under test.
- Replacing a tool MUST update its row in the Tools table and re-run every gate in the same pull request.
- A pull request MUST contain at most one dependency upgrade.

## Selection and Review

- An existing dependency MUST be reused or extended before a new one is added.
- Before a device library is chosen, its licence, advisories, and maintainer activity MUST be assessed and recorded.
- The device library MUST be reviewed monthly and upgraded immediately on a relevant advisory.
- Test tooling MUST be reviewed quarterly.
- A dependency with a native or C extension MUST NOT be added without an exception recorded in the register in `SECURITY.md` (SR-010, SR-011).

## Vulnerabilities

- `pip-audit` MUST run on every build, and a relevant high or critical advisory MUST block a release (CI-069).
- A vulnerability fix MUST ship within 7 days for critical, 30 days for high, and 90 days for medium, each with a regression test.

## GitHub Actions

- Every GitHub Action MUST be pinned to a full commit SHA with the tag in a comment.
- Workflow permissions MUST default to `contents: read`, and checkout MUST set `persist-credentials: false`.
- Dependabot MUST be enabled weekly for `github-actions` and `pip`.

## Enforcement

- Branch protection with the required checks `Lint, types and tests`, `hassfest`, and `HACS validation` is the enforcing control.

## Sources

- The pinning and review rows come from the coding instructions CI-066 and the implementation instructions, Tools, IU-04, and Workflows.
- The timelines come from the implementation instructions SEC-19 and the technical requirements, Security Testing.
- The supply chain rows follow NIST SP 800-218 v1.1 as cited in the coding instructions.
