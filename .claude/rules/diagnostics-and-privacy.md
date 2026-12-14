---
paths:
  - "custom_components/*/diagnostics.py"
  - "custom_components/*/application/issues.py"
  - "custom_components/*/__init__.py"
---

# Diagnostics and Privacy Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to diagnostics, repair issues and entry removal.

## Diagnostics

- diagnostics.py MUST redact the password, host, port, pinned fingerprint, unique_id and title through TO_REDACT and async_redact_data.
- Diagnostics MUST contain statistics only and MUST NOT contain anything that identifies the device or the home.
- The diagnostics output MUST be reviewed by hand and any leaking key MUST be added to TO_REDACT or dropped.
- The diagnostics test MUST assert that secret, ciphertext, host, port, pin and serial are absent.

## Repair Issues

- Repair issues MUST pass config_entry_id and MUST NOT be deleted on unload.
- Repair issue placeholders MUST NOT carry a secret, host, port or pinned fingerprint.

## Data Minimisation and Removal

- Setup MUST collect only the data the operation needs and MUST store nothing extra.
- The integration MUST NOT use behavioural analytics.
- Removing a config entry MUST delete its ciphertext and removing the last entry MUST delete the key store.
- Data MUST be classified with credentials and keys as Restricted, address, port and serial as Confidential, and fingerprint and states as Internal.

## Enforcement

- The diagnostics test and the log-capture test enforce this file, and it only explains the intent.

## Sources

- technical.implementation.instructions.md
- security.architecture.requirements.instructions.md
- technical.requirements.instructions.md
