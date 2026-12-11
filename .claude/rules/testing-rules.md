---
paths:
  - "tests/**/*.py"
  - "tests/fixtures/**/*"
---

# Testing Rules

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Determinism and Isolation

- Every change MUST have at least one deterministic test that uses no real network, no real clock, and no shared global state (CI-019, CI-020).
- Tests MUST use the `freezer` fixture for time and fixed seeds for randomness.
- Tests MUST NOT use a real device or production data.
- Platform fixtures and existing test fixtures MUST be reused before a new fixture is added.

## Structure

- The test tree MUST mirror the source, and each test module MUST be named `test_<module>.py` after the module it tests.
- Every test parameter MUST have a concrete type annotation (CI-011).
- The markers `security`, `perf`, and `soak` MUST be registered in `pyproject.toml`.

## Doubles and Fixtures

- Adapters MUST be tested against stubs or the aiohttp emulator under `tests/emulator/`, and the library MUST be patched where the adapter imports it.
- JSON fixtures under `tests/fixtures/` MUST have identifiers and secrets removed.
- Pinning certificates MUST be built at test time on loopback and MUST NOT be committed.

## Required Coverage of Behaviour

- Config-flow tests MUST cover each error followed by a created entry, a duplicate abort, a lost key and a changed certificate on reauthentication, and the same and a different device on reconfiguration.
- A read-only user MUST receive `Unauthorized` on state-changing actions, tested with `hass_read_only_user`.
- The diagnostics test MUST assert that no secret, ciphertext, host, port, pin, or serial appears in the dump.
- Security tests MUST cover transport failure and downgrade, encryption at rest, log exclusion of secrets, and access denial.
- Each of FR-01 to FR-08 MUST trace to at least one test.

## Hygiene

- A flaky test MUST get an issue within one working day and a fix within five working days.
- A test MUST NOT be skipped, marked expected-fail, or deleted to make a gate pass.
- A coverage, performance, or soak threshold MUST NOT be lowered or raised to make a test pass.

## Sources

- The determinism rows come from the coding instructions CI-006, CI-019, and CI-020.
- The behaviour rows come from the implementation instructions IU-07 to IU-09, IU-13, and the Test tooling section.
- The security test rows come from the security requirements, Assurance.
