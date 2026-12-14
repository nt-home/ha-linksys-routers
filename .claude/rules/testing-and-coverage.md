---
paths:
  - "tests/**/*.py"
  - "pyproject.toml"
  - "requirements_test.txt"
---

# Testing and Coverage Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to every test and to the pytest configuration.

## Test Design

- Every change MUST include at least one deterministic test that fails without the change.
- Tests MUST NOT use the real network, the real clock, shared global state or a real device.
- Time MUST be controlled with the freezer fixture and datetime MUST NOT be patched.
- Platform test fixtures such as hass and MockConfigEntry MUST be reused instead of custom harnesses.
- Each unit MUST be testable without a running platform instance or a real device.
- Each functional requirement FR-01 to FR-08 MUST be traced to at least one test case.

## Coverage

- Whole-package line and branch coverage MUST be at least 95 percent, checked with pytest --cov-fail-under=95.
- Line coverage of the domain and application layers MUST be at least 90 percent.
- Line coverage of config_flow.py and diagnostics.py MUST be 100 percent.
- Runs of a single test file MUST pass --no-cov.

## Security and Performance Tests

- Security tests MUST live in tests/test_security.py with the security marker.
- A hostile payload MUST be stored as a JSON file under tests/fixtures/payloads/ and replayed by a security-marked test.
- Recorded device responses MUST be JSON under tests/fixtures/ with every identifier and secret removed.
- Certificates for pinning tests MUST be generated at test time in a temporary directory and MUST NOT be committed.
- Performance and soak tests MUST use the perf and soak markers with p95 refresh under 50 percent of the interval and memory growth under 100000 bytes.
- A flaky test MUST NOT be silently quarantined and MUST get an issue within 1 working day and a fix within 5 working days.

## Enforcement

- The CI workflow with the coverage gates enforces this file, and a merge MUST NOT happen while a gate fails.

## Sources

- coding.instructions.md
- technical.implementation.instructions.md
- technical.requirements.instructions.md
