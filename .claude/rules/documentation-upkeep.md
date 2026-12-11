---
paths:
  - "README.md"
  - "CHANGELOG.md"
  - "SECURITY.md"
  - "docs/**/*.md"
---

# Documentation Upkeep

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Keeping Documents Current

- `README.md`, `CHANGELOG.md`, `quality_scale.yaml`, and every affected `docs/` document MUST be updated in the same change that invalidates them (CI-030).
- `CHANGELOG.md` MUST follow Keep a Changelog 1.1.0 headings and Semantic Versioning 2.0.0.
- `README.md` MUST cover what the integration connects to, installation, configuration and options, supported devices, update frequency, entities and actions, known limitations, troubleshooting, removal, a security and privacy statement, and the support period.
- `SECURITY.md` MUST hold the private reporting route, the fix timelines, and the exception register with the columns Identifier, Control, Reason, Compensating control, Owner, and Expiry.
- An exception in the register MUST expire within 12 months.

## Writing Style

- Documents MUST use the modal verbs of RFC 2119 as defined in BCP 14 (CI-080).
- Prose SHOULD be plain, direct, and in the present tense, and acronyms SHOULD be defined at first use (CI-081).
- Layers, modules, rules, and data classes MUST carry the same names as the requirements documents (CI-082).
- Placeholders MUST be written in braces, and examples MUST use `example_device`, `device.example.invalid`, and `example-secret`.
- Documents SHOULD link to each other with relative links.
- A document MUST NOT contain a real host, serial, credential, or personal data.

## Review of Cited Standards

- The standards tables in the requirements documents SHOULD be re-checked against the publishers' pages at least once a year.
- A standard that is still a draft MUST be labelled as a draft where it is cited.

## Sources

- The upkeep rows come from the coding instructions CI-030 and CI-080 to CI-084 and from the implementation instructions IU-12 and the Style section.
- The exception register comes from the implementation instructions, SEC-CHECK and Exception register.
- The annual review comes from the security requirements, Assurance.
