---
paths:
  - "custom_components/**/*.py"
  - "tests/**/*.py"
---

# Secrets and Cryptography

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Storage of Secrets

- Credentials MUST be stored only in the platform protected storage and MUST be encrypted (CI-062, SR-020).
- The host, port, and secret in a config entry MUST be stored as ciphertext carrying the prefix `enc:v1:` (SR-001).
- A credential MUST NOT be hard-coded, committed, or passed on a command line.
- The key store MUST be a private `Store` file named `{DOMAIN}.key`, and the pattern `*.key` MUST stay in `.gitignore`.
- Keys MUST be kept apart from the data they protect.

## Cryptography

- Code MUST use only platform-provided or approved cryptography, and MUST NOT implement a custom scheme (CI-063).
- Encryption MUST use `Fernet` and `MultiFernet` from the `cryptography` package that Home Assistant ships, and the newest key MUST encrypt.
- Any failure to decrypt MUST raise `SecretUnavailableError`, and decryption MUST NOT create a key, so that a lost key triggers reauthentication.
- Nonces, tokens, and keys MUST come only from the runtime cryptographically secure random generator.
- Claude MUST stop and ask the user before introducing an algorithm that the project documents do not name.

## Handling in Memory

- Decryption MUST happen only where a client is built or a flow compares the stored target, and the result MUST NOT be stored on the entry (SR-005).
- Decrypted settings MUST be deleted with `del` once the client is built (SR-006).
- Sensitive values SHOULD be wiped with the strongest mechanism the runtime supports, and the Python limit MUST be recorded as an exception in the register in `SECURITY.md` (SR-009).

## Key Lifecycle

- A key MUST be rotated at least every 365 days, and the new key MUST be saved before any entry is re-encrypted (SR-004).
- Only the newest and the previous key MUST be kept after rotation, and the previous key MUST be retired after one day once every entry opens with the newest key alone.
- `async_remove_entry` MUST destroy the key only when no entry of the domain remains.
- The rotation steps are a procedure in the implementation instructions CFG-1 and MUST be run from there and not improvised.

## Transport

- Connections MUST use TLS 1.3, and an older version MAY be used only as a documented, time-boxed exception recorded in `SECURITY.md`.
- Peer certificates MUST be verified, the `ssl` value MUST default to verification on, and a pinned fingerprint MUST be enforced on every request.
- `CERT_NONE` MUST appear only in `infrastructure/tls.py`.
- A failed authentication, certificate mismatch, or downgrade MUST end the connection and MUST NOT fall back to an unauthenticated or unencrypted channel.

## Tests and Samples

- Tests and samples MUST use placeholders such as `example.invalid` and `example-secret` (CI-068).
- A private key, token, or real credential MUST NOT appear in the repository, and test pinning certificates MUST be built at test time in a temporary directory.

## Enforcement

- Secret scanning in CI, the Ruff `S` rule family, and the static check in `quality-gates-and-definition-of-done.md` are the enforcing controls.
- A permission deny rule for reading `*.key` files and `.env` files is the recommended control for Claude itself.

## Sources

- The storage and cryptography rows come from the coding instructions CI-062, CI-063, and CI-068 and the security requirements SR-001, SR-004, SR-005, SR-006, SR-009, and SR-020.
- The key lifecycle and transport rows come from the implementation instructions IU-03, IU-04, and the Config and secrets section, and from the security requirements, Secure Communication.
