---
paths:
  - "custom_components/**/*.py"
  - "custom_components/**/*.json"
  - "tests/**/*.py"
---

# Privacy and Data Protection

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Data Minimisation

- The integration MUST collect only the device address and the credential and MUST NOT add analytics or telemetry.
- Data MUST be used only for device communication.
- Sharing diagnostics MUST remain opt-in.
- Confidential data MUST be held in memory only while it is processed.
- The device tracker platform MUST be opt-in, and its registry entries MUST be disabled by default.

## Data Classes

- Restricted data, which is credentials, tokens, and keys, MUST receive the strongest controls and MUST be encrypted at rest.
- Confidential data, which is device data, configuration, and diagnostics, MUST be excluded from diagnostics unless it is redacted.

## Diagnostics

- Diagnostics MUST redact the password, host, port, pinned fingerprint, unique id, and title.
- Diagnostics MUST return only the model, the firmware, and coordinator statistics.
- Personal data MUST NOT appear in logs, fixtures, samples, or entity states (SR-024).

## Retention and Erasure

- Removing a config entry MUST delete its ciphertext and its audit events at the next storage write.
- Removing the last entry of the domain MUST delete the key.
- Claude MUST ask the user before defining a retention period, because the documents define none.

## Enforcement

- The diagnostics test described in `testing-rules.md` is the enforcing control for redaction.

## Sources

- The minimisation and erasure rows come from the technical requirements, Data Protection and Privacy, and from the implementation instructions IU-08 and IU-10.
- The data classes come from the security requirements, Data classes.
- The design principle follows GDPR 2016/679 Article 25 as cited in the technical requirements, Compliance.
