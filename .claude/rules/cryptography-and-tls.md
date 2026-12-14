---
paths:
  - "custom_components/*/infrastructure/**/*.py"
  - "custom_components/*/application/credentials.py"
  - "custom_components/*/config_flow.py"
---

# Cryptography and TLS Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to the infrastructure layer, the credential store and the config flow.

## Algorithms

- Code MUST NOT implement a custom cryptographic scheme and MUST use only approved platform or library operations.
- Encryption at rest MUST use cryptography.fernet with the enc:v1: prefix, encrypting with the newest key and decrypting with any held key.
- Nonces, tokens and keys MUST be drawn only from the cryptographically secure random source of the runtime.
- Algorithm and key-size policy MUST be isolated in one decision point.

## Transport

- Peer connections MUST use TLS 1.3 and an older version MUST be a documented exception in SECURITY.md that expires within 12 months.
- Code MUST NOT send sensitive data over an unencrypted or unauthenticated path even to keep a connection available.
- Certificate verification MUST default to True and MUST be bypassed only through the explicit fingerprint pin path.
- A fingerprint pin MUST be enforced on every request and MUST NOT be replaced without a reconfiguration.
- A pin mismatch MUST be refused before any credential is sent and MUST be raised from None so no fingerprint leaks.
- A malformed stored pin MUST fail closed.
- CERT_NONE MUST appear exactly once, in infrastructure/tls.py.

## Key Lifecycle

- Keys MUST be rotated at least every 365 days or immediately on suspected compromise, re-encrypting every entry before any entry is updated.
- The previous key MUST be retired only after 1 day and only when every entry opens with the newest key alone.
- The key store MUST be deleted only when the last config entry is removed.

## Enforcement

- The security-marked tests, the pinning tests and the CERT_NONE grep of SEC-CHECK enforce this file, and it only explains the intent.

## Sources

- coding.instructions.md
- technical.implementation.instructions.md
- technical.requirements.instructions.md
- security.architecture.requirements.instructions.md
