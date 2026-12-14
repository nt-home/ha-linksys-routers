---
paths:
  - "custom_components/**/*.py"
  - "tests/**/*.py"
---

# Secrets and Logging Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to every Python file of the integration package and of the tests.

## Logging

- Credentials, tokens, keys, hosts, ports, pinned fingerprints, device serials and raw payloads MUST NOT be written to logs, exceptions or diagnostics.
- Logging MUST use lazy percent-s arguments and one logger per module created with the module name.
- Device-supplied exception text MUST NOT be logged.
- The integration MUST NOT emit telemetry unless the user opts in.

## Credential Storage

- Credentials MUST be stored only in the platform protected storage as encrypted values and MUST NOT be hard-coded, committed or passed on command lines.
- Host, port and password MUST be stored only as enc:v1: ciphertext in the config entry.
- Encryption keys MUST be stored only in the private key store, apart from the ciphertext, and MUST NOT be logged.
- Decryption MUST happen only where the client is built or a flow compares the stored target, and the plaintext MUST be dropped right after use.
- Plaintext credentials MUST NOT be kept on the config entry or in runtime data.
- The secret field of a settings model MUST use repr=False so that it never appears in a representation or a traceback.
- A submitted secret MUST NOT be echoed back into a form.
- Credentials MUST be rotated when compromise is suspected.

## Audit and Test Data

- Each privileged action MUST write one audit record with event, outcome and entry id and without any secret value.
- Audit parameters MUST NOT carry a secret, host, port or fingerprint.
- Tests and samples MUST use placeholders such as example.invalid and example-secret and MUST NOT use real values.
- The pattern \*.key MUST stay in .gitignore and a key file MUST NOT be committed.

## Enforcement

- Repository secret scanning with push protection and the private-key grep of SEC-CHECK enforce this file, and it only explains the intent.

## Sources

- coding.instructions.md
- technical.implementation.instructions.md
- technical.requirements.instructions.md
- security.architecture.requirements.instructions.md
