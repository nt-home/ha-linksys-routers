## Overview

This document provides low-level, step-by-step implementation instructions that let a developer build, verify and release a custom Home Assistant integration without further design decisions. It is written for the developers who implement the integration, the reviewers who accept each change, the release managers who publish it and the maintainers who operate it after release. The project it describes is a Python integration that runs inside the Home Assistant single-process event loop, talks to one kind of device or service through an external device library, stores its credentials encrypted, and is published through the Home Assistant Marketplace, which reads the same catalogue as HACS (Home Assistant, "Get into the catalog", 2026, https://contributors.home-assistant.io/marketplace/guides/catalog/).

The instructions implement the [layer architecture requirements](../requirements/layer.architecture.requirements.instructions.md), the [security architecture requirements](../requirements/security.architecture.requirements.instructions.md) and the [technical requirements](../requirements/technical.requirements.instructions.md.md), and they apply the standards of the [coding instructions](./coding.instructions.md) without restating them. A conflict between documents is resolved in favour of the security requirements for security matters and of the more specific requirement otherwise. Each procedure that follows names the requirement it satisfies, so a reviewer can trace every step back to its source.

The document is generic: it applies to any integration that follows the four-layer architecture, and it uses placeholders for project-specific values. The placeholder {DOMAIN} is the integration domain, {REPO} is the repository, {DEVICE-LIB} is the external device library, and {OWNER} is the repository owner. Code samples use the example domain `example_device`, the example host `device.example.invalid` and the example secret `example-secret`, and every one of them is an example value that never refers to a real system.

**How to use the procedures.** Work through the procedures in the order of the implementation units IU-01 to IU-15 in the Component Implementation Map, because each unit depends only on earlier units. Every procedure states a goal, preconditions, numbered actions, a verification check, an expected outcome and a failure path, and a unit is complete only when its check shows the expected outcome. Controls are numbered SEC-01 onwards, rollback points RB-01 onwards, risks RISK-01 onwards, and runbook entries RUN-01 onwards. Regulatory content in this document is engineering guidance and is not legal advice.

## Scope and Prerequisites

This section defines what is implemented and what must exist before implementation starts. A reader is ready to begin when every verification check in Prerequisites and Environment Setup shows its expected result and every row of Scope and Objectives is understood.

### Scope and Objectives

**Deliverables.** Each row names an implementation unit and the requirements it satisfies.

- IU-01 delivers the repository scaffold, tooling configuration and manifest skeleton and satisfies CI-011, CI-045, CI-048 to CI-054 and QS-01.
- IU-02 delivers the domain layer with models, errors, port contracts and validation rules and satisfies FR-04, CI-010, CI-042 and CI-060.
- IU-03 delivers the secret protection pair of cipher and key vault and satisfies SR-001, SR-004, SR-005, SR-006, SR-009 and SR-020.
- IU-04 delivers the infrastructure adapter and payload mapper and satisfies FR-02, SR-002, SR-003, SR-010, SR-015 and CI-065.
- IU-05 delivers the adapter factory, the onboarding use case and the audit helper and satisfies SR-019, SR-022 and CI-071.
- IU-06 delivers the coordinator module and satisfies FR-02, FR-03, FR-08, PERF-01 to PERF-03 and CI-014 to CI-016.
- IU-07 delivers the service and action module and satisfies FR-04, SR-017, SR-018 and SR-019.
- IU-08 delivers diagnostics and repair issues and satisfies FR-06, SR-002, SR-007, SR-008 and SR-024.
- IU-09 delivers the config flow with setup, reauthentication, reconfiguration and options steps and satisfies FR-01, FR-05, SR-017 and SR-018.
- IU-10 delivers the setup module with unload, removal and migration hooks and satisfies FR-01, FR-07, SR-005 and SR-020.
- IU-11 delivers the entity base and entity platforms and satisfies FR-03, FR-08, SR-024 and CI-067.
- IU-12 delivers translations, icons, brand assets and user documentation and satisfies the translation, documentation and brand rules of the quality scale.
- IU-13 delivers the consolidated test suite and architecture checks and satisfies TST-01 to TST-05.
- IU-14 delivers the continuous integration pipeline with its quality and security gates and satisfies REL-01, TST-04, SR-025 and CI-066.
- IU-15 delivers the release, Marketplace publication and operations procedures and satisfies REL-02, REL-03, OPS-01 to OPS-04, SR-021, SR-025 and SR-026.

**Exclusions.** The following items are outside this implementation.

- The device library itself is built and released as a separate project and is consumed here as a pinned dependency.
- No public HTTP interface is created, so OpenAPI descriptions and RFC 9457 error bodies apply only if such an interface is added later.
- No separate database is created, because the platform storage registry is the system of record.
- No YAML configuration is supported, because device and service integrations are configured through the UI config flow (Home Assistant, "ADR-0010 Integration configuration", 2020, https://github.com/home-assistant/architecture/blob/master/adr/0010-integration-configuration.md).
- No telemetry leaves the user's home installation.
- Contribution of the integration to Home Assistant Core is not part of this work.
- Legal interpretation and certification decisions are not part of this work.

**Measurable objectives.** Each objective has a number, a unit and the section that proves it.

- Line coverage on the domain and application layers is at least 90 percent, proved in Test Implementation.
- Line and branch coverage over the whole package is at least 95 percent, proved in Test Implementation.
- Config flow and diagnostics modules have 100 percent line coverage, proved in Test Implementation.
- Ruff reports 0 findings and strict mypy reports 0 errors on every change, proved in Build and CI/CD Implementation.
- The 95th percentile refresh duration is below 50 percent of the poll interval, proved in Test Implementation.
- Zero synchronous input or output calls run on the event loop and every event-loop callback finishes in under 100 milliseconds, proved in Test Implementation.
- No dependency advisory of high or critical severity is open at release, proved in Build and CI/CD Implementation.
- One software bill of materials in CycloneDX format is published with each release, proved in Deployment and Release Procedures.
- Recovery by reinstalling the previous release completes in under 1 hour, proved in Migration and Rollback Procedures.
- The early-adopter period lasts 7 days before general availability, proved in Deployment and Release Procedures.

### Prerequisites and Environment Setup

**Accounts and access.** The implementer needs the following.

- A GitHub account with administrator rights on {REPO} and two-factor authentication enabled.
- A second GitHub account that can approve pull requests, because merging requires one approving review from someone other than the author (CI-056).
- Network access to https://pypi.org and https://github.com for dependency installation and continuous integration.
- Access to a test device, or a device emulator that speaks the device protocol, because tests never use real devices or production data.
- A Home Assistant 2026.11 instance for release smoke checks, which is a disposable test instance and never a production instance.

**Tools and versions.** Versions were confirmed on 2026-12-01 against the publisher pages listed in References and Sources.

| Tool | Version | Verify command | Expected output |
| --- | --- | --- | --- |
| Python | 3.14 with patch 3.14.2 or newer | `python3.14 --version` | `Python 3.14.` followed by a patch of 2 or higher |
| uv | Any current release, verified with 0.12.3 | `uv --version` | `uv ` followed by a version number |
| Home Assistant Core | 2026.11.3 pulled in by the test plugin | `python -c "import homeassistant.const as c; print(c.__version__)"` | `2026.11.3` |
| pytest-homeassistant | 2026.11.3, always equal to the Home Assistant version | `pip show pytest-homeassistant` | `Version: 2026.11.3` |
| pytest | 9.0.3 as pinned by pytest-homeassistant | `pytest --version` | `pytest 9.0.3` |
| Ruff | 0.17.6 | `ruff --version` | `ruff 0.17.6` |
| mypy | 2.4.1 | `mypy --version` | `mypy 2.4.1` followed by a build note |
| Pylint | 4.1.4 | `pylint --version` | `pylint 4.1.4` |
| pytest-cov | 7.1.0 | `pip show pytest-cov` | `Version: 7.1.0` |
| pip-audit | 2.10.1 | `pip-audit --version` | `pip-audit 2.10.1` |
| cyclonedx-bom | 9.0.0 | `cyclonedx-py --version` | `9.0.0` |

> Assumption: The coding instructions state pytest 9.2.0, but pytest-homeassistant 2026.11.x pins pytest 9.0.3 and the two cannot be installed together, so this document uses 9.0.3 and records the difference as OPEN-01.

> Assumption: A machine with 4 GB of free memory and 2 GB of free disk space is enough for the development environment, because the verified environment used 742 MB of disk.

**Setup procedure ENV-1: create the development environment.**

**Goal.** Create a reproducible Python 3.14 environment that matches the pinned tool versions of IU-01.

**Preconditions.** Python 3.14.2 or newer and uv are installed and the repository {REPO} is cloned to the current directory.

1. Create the virtual environment with the command below.

```bash
uv venv --python 3.14 .venv
```

2. Write the pinned test requirements file with the command below.

```bash
cat > requirements_test.txt <<'EOF'
pytest-homeassistant==2026.11.3
pytest-cov==7.1.0
ruff==0.17.6
mypy==2.4.1
pylint==4.1.4
pip-audit==2.10.1
cyclonedx-bom==9.0.0
EOF
```

3. Install the requirements into the environment with the command below.

```bash
uv pip install --python .venv/bin/python -r requirements_test.txt
```

4. Activate the environment with `source .venv/bin/activate`.

**Verification check.** Run `python --version && ruff --version && mypy --version && pytest --version` and compare the output with the table above.

**Expected outcome.** Python reports 3.14.x, Ruff reports 0.17.6, mypy reports 2.4.1 and pytest reports 9.0.3, and the directory `.venv` exists and is ignored by git.

**On failure.** If the plugin version cannot be resolved, confirm the matching Home Assistant release exists on PyPI, because upload problems have delayed a release before (home-assistant/core issue 190470, 2026), and pin the newest published plugin version instead.

**Setup procedure ENV-2: configure editor and git hygiene.**

**Goal.** Keep generated files and secrets out of version control.

**Preconditions.** ENV-1 passed.

1. Create `.gitignore` with the entries `.venv/`, `.sbom-venv/`, `dist/`, `__pycache__/`, `.pytest_cache/`, `.mypy_cache/`, `.ruff_cache/`, `.coverage` and `*.key`.
2. Enable two-factor authentication on the GitHub account and require signed commits on the default branch when the organisation policy allows it.
3. Install the pre-commit hook with `printf '#!/bin/sh\nruff check . && ruff format --check .\n' > .git/hooks/pre-commit && chmod +x .git/hooks/pre-commit`.

**Verification check.** Run `git status --short` after creating a file `.venv/x` and a file `secret.key`.

**Expected outcome.** Neither file appears in the output.

**On failure.** Correct the ignore patterns and re-run the check before the first commit.

### Requirements Traceability

The table maps every requirement of the project requirements documents to its implementation unit and verification. The labels FR-01 to FR-08 and SR-001 to SR-026 come from the technical and security requirements, CI-xxx labels come from the coding instructions, and the labels PERF, TST, REL, OPS, PRIV, QS and T come from this document or the technical requirements as noted. The labels PERF-01 to PERF-05, TST-01 to TST-06, REL-01 to REL-03, OPS-01 to OPS-04, PRIV-01 to PRIV-02 and QS-01 name unnumbered targets of the technical requirements in table order, and the threats T1 to T10 are those of the technical requirements.

| Requirement | Implementation Unit | Verification |
| --- | --- | --- |
| FR-01 set up from the UI with one instance per device | IU-10, IU-09 | `pytest tests/test_config_flow.py` covers the user step and the duplicate abort |
| FR-02 acquire device data on a fixed interval | IU-04, IU-06 | `pytest tests/test_coordinator.py` and the adapter tests |
| FR-03 publish states from one shared snapshot | IU-06, IU-11 | Entity state test reads `sensor` states after one refresh |
| FR-04 execute registered actions with validated parameters | IU-02, IU-07 | Action tests including the administrator-only check |
| FR-05 re-authenticate without losing configuration | IU-09 | Reauthentication test asserts the same entry is updated |
| FR-06 export redacted diagnostics | IU-08 | Diagnostics test asserts no secret, address or identity appears |
| FR-07 unload cleanly leaving no background work | IU-10 | Unload test asserts state NOT_LOADED and no lingering listeners |
| FR-08 mark entities unavailable on repeated failure and recover | IU-06, IU-11 | Coordinator failure test asserts unavailable then recovered |
| SR-001 encrypt sensitive data before storage, keys held apart | IU-03 | Flow test asserts the stored value starts with the cipher prefix and the key lives in a separate store |
| SR-002 authenticated encrypted channel on every crossing | IU-04, IU-08 | Adapter passes the verification flag, and the insecure transport repair issue test passes |
| SR-003 end-to-end confidentiality with no intermediary key holder | IU-04 | Review check SEC-03 and the egress test show only the configured host is contacted |
| SR-004 key generation, rotation, backup and destruction | IU-03, IU-07, IU-15 | Rotation test and key removal test |
| SR-005 decrypt only when necessary | IU-03, IU-10 | Setup test asserts the secret is decrypted once and not stored on the entry |
| SR-006 clear text for the shortest time | IU-10 | Code review of `del secret` and the SEC-06 check |
| SR-007 no secrets in swap, dumps or diagnostic output | IU-08 | Diagnostics test and platform protections noted in SEC-07 |
| SR-008 no secrets in logs, metrics, errors or traces | IU-05, IU-08 | Log capture test asserts no secret in captured logs |
| SR-009 wipe memory after use | IU-10 | Documented exception EXC-01 and the SEC-09 review check |
| SR-010 memory-safe technology where applicable | IU-04, IU-14 | Dependency review SEC-10 and the exception register |
| SR-011 exceptions to SR-010 documented and compensated | IU-14 | Exception register entries in SECURITY.md |
| SR-012 memory-unsafe roadmap reviewed annually | IU-15 | Annual review runbook RUN-09 |
| SR-013 least privilege per component | IU-13 | Architecture test `tests/test_architecture.py` |
| SR-014 file access confined to own storage paths | IU-03, IU-13 | Review check SEC-14 and a search for file access outside the storage helper |
| SR-015 egress limited to configured peers | IU-02, IU-04 | Host validation tests and the no-redirect check |
| SR-016 containment of a single component compromise | IU-06, IU-13 | Boundary exception tests and audit record tests |
| SR-017 every action authenticated before processing | IU-09, IU-07 | Administrator-only action test |
| SR-018 authorisation per action on least privilege | IU-09, IU-07 | Read-only user action test |
| SR-019 privileged operations separated and audited | IU-05, IU-07 | Audit record assertions in flow and action tests |
| SR-020 credentials only in protected storage | IU-03, IU-10 | Flow test and a repository secret scan |
| SR-021 annual access and credential review | IU-15 | Annual review runbook RUN-08 |
| SR-022 security events logged with timestamp, source, outcome | IU-05 | Log capture test asserts event, outcome and entry fields |
| SR-023 audit logs protected and retained | IU-05, IU-15 | Platform log controls recorded in the compliance table |
| SR-024 no secrets in any log or diagnostic channel | IU-05, IU-08 | Log capture and diagnostics tests |
| SR-025 vulnerability timelines and verified updates with release notes | IU-14, IU-15 | Advisory scan gate and release notes check |
| SR-026 incident response plan exercised yearly | IU-15 | Incident exercise record under RUN-10 |
| PERF-01 no event-loop blocking, callbacks under 100 ms | IU-06 | `python -X dev -m pytest` shows no blocking or slow-callback warnings |
| PERF-02 p95 refresh under 50 percent of the interval | IU-06, IU-13 | Performance suite `pytest -m perf` |
| PERF-03 state publication within one event-loop turn | IU-06, IU-11 | Entity state test after a single awaited refresh |
| PERF-04 setup within platform timeout budgets | IU-10 | Setup test with a delayed simulated device |
| PERF-05 bounded memory and no unbounded caches | IU-06, IU-13 | Soak test `pytest -m soak` |
| TST-01 domain and application coverage at least 90 percent | IU-13 | `pytest --cov-fail-under=95` and the per-layer coverage report |
| TST-02 every FR traced to a test | IU-13 | Traceability table above and test names |
| TST-03 end-to-end flow in continuous integration | IU-13, IU-14 | End-to-end test runs in the CI job |
| TST-04 security suite, scans and fuzz corpus on every change | IU-13, IU-14 | Security marker suite and scan jobs |
| TST-05 load, stress, soak and spike tests before release | IU-13 | Performance suite results attached to the release |
| TST-06 vulnerability fix timelines 7, 30 and 90 days | IU-14, IU-15 | SECURITY.md policy and advisory log |
| REL-01 lint, test and scan gates then peer review | IU-14 | Branch protection and required checks |
| REL-02 seven-day early-adopter period | IU-15 | Pre-release promotion record |
| REL-03 rollback by reinstalling the previous release | IU-15 | Rollback rehearsal record RB-01 |
| OPS-01 backup restore tested once per release cycle | IU-15 | Restore rehearsal record RB-03 |
| OPS-02 recovery objectives of one backup cycle and one hour | IU-15 | Restore rehearsal duration under 1 hour |
| OPS-03 monitoring surface and alert thresholds | IU-06, IU-08 | Diagnostics fields and log tests |
| OPS-04 monthly dependency review and annual standards re-check | IU-15 | Runbook RUN-07 and RUN-11 records |
| PRIV-01 data minimisation at setup | IU-09 | Flow test asserts only host, secret and verification flag are stored |
| PRIV-02 erasure on entry removal | IU-03, IU-10 | Removal test asserts the key store is destroyed with the last entry |
| QS-01 quality scale rules marked done or exempt | IU-12 | hassfest run and `quality_scale.yaml` review |
| T1 malicious input | IU-02, IU-09, IU-07 | Host validation and schema tests |
| T2 blocking call freezes the loop | IU-04, IU-06 | PERF-01 check and rule ASYNC in Ruff |
| T3 logic flaw leaks data across entities | IU-11 | Entity unique identifier and snapshot isolation tests |
| T4 excessive resource use | IU-06, IU-07 | Back-off test and action coalescing review |
| T5 credential theft from storage | IU-03 | SEC-01 and SEC-20 checks |
| T6 tampering with stored configuration | IU-10, IU-09 | Validation at setup and the wrong device test |
| T7 command interception or downgrade | IU-04 | SEC-02 transport checks |
| T8 crafted device payload | IU-04 | Hostile payload corpus test |
| T9 stolen session invokes actions | IU-07 | Administrator-only action test |
| T10 malicious or compromised update | IU-14, IU-15 | Provenance attestation verification |
| CI-001 to CI-006 core principles | IU-01 to IU-13 | Review checklist and Ruff |
| CI-010 inward-only imports | IU-13 | `tests/test_architecture.py` |
| CI-011 one domain folder and platform file layout | IU-01 | hassfest and the directory tree check |
| CI-012 to CI-018 coding standards | IU-02 to IU-11 | Ruff, Pylint and review |
| CI-019 to CI-020 coverage and deterministic tests | IU-13 | Coverage gate and no-network fixture |
| CI-021 to CI-022 constants and no dead code | IU-01 | Ruff and review |
| CI-028 to CI-030 documentation standards | IU-12 | Ruff docstring rules and review |
| CI-031 to CI-034 performance standards | IU-06 | Performance suite |
| CI-040 to CI-044 design principles | IU-02 to IU-06 | Review and the port contract test |
| CI-045 to CI-047 gate enforcement | IU-14 | Required status checks |
| CI-048 to CI-054 lint, format and type standards | IU-01, IU-14 | `ruff check`, `ruff format --check`, `mypy custom_components` |
| CI-055 to CI-059 review standards | IU-14 | Pull request template and branch protection |
| CI-060 to CI-071 security standards | IU-02 to IU-11 | SEC controls |
| CI-080 to CI-084 style standards | All units | Style and Tone Standards section |

## Implementation Architecture

This section describes the physical structure that implementers create. The structure follows the [layer architecture requirements](../requirements/layer.architecture.requirements.instructions.md), uses their layer names exactly, and does not restate the design rationale.

### Repository and Module Structure

The repository holds exactly one integration, because the Marketplace installs only the first folder it finds under `custom_components/` (Home Assistant, "Repository structure", 2026, https://contributors.home-assistant.io/marketplace/reference/repository-structure/).

```text
{REPO}/
├── .github/
│   ├── dependabot.yml
│   └── workflows/
│       ├── ci.yml
│       ├── validate.yml
│       └── release.yml
├── custom_components/
│   └── {DOMAIN}/
│       ├── __init__.py
│       ├── config_flow.py
│       ├── const.py
│       ├── coordinator.py
│       ├── diagnostics.py
│       ├── entity.py
│       ├── icons.json
│       ├── manifest.json
│       ├── quality_scale.yaml
│       ├── services.py
│       ├── services.yaml
│       ├── strings.json
│       ├── <platform>.py
│       ├── application/
│       │   ├── audit.py
│       │   ├── credentials.py
│       │   ├── factory.py
│       │   ├── issues.py
│       │   └── onboarding.py
│       ├── brand/
│       │   └── icon.png
│       ├── domain/
│       │   ├── errors.py
│       │   ├── models.py
│       │   ├── ports.py
│       │   └── validation.py
│       ├── infrastructure/
│       │   ├── adapter.py
│       │   ├── cipher.py
│       │   └── mapper.py
│       └── translations/
│           └── en.json
├── docs/
│   ├── instructions/
│   └── requirements/
├── tests/
│   ├── conftest.py
│   ├── fixtures/
│   │   └── payloads/
│   ├── test_architecture.py
│   ├── test_config_flow.py
│   ├── test_coordinator.py
│   ├── test_credentials.py
│   ├── test_diagnostics.py
│   ├── test_end_to_end.py
│   ├── test_fuzz_corpus.py
│   ├── test_init.py
│   ├── test_mapper.py
│   ├── test_onboarding.py
│   ├── test_performance.py
│   ├── test_sensor.py
│   ├── test_security.py
│   ├── test_services.py
│   └── test_validation.py
├── CHANGELOG.md
├── LICENSE
├── README.md
├── SECURITY.md
├── hacs.json
├── pyproject.toml
└── requirements_test.txt
```

Replace {REPO} with the repository directory, {DOMAIN} with the integration domain and `<platform>.py` with one file per entity platform such as `sensor.py`.

**Governing rules.** One rule governs each directory.

- `custom_components/{DOMAIN}/` holds every file the integration needs at run time, because the Marketplace copies only this folder.
- `custom_components/{DOMAIN}/domain/` imports only the standard library and itself, so it never imports `homeassistant`, the device library or any other layer (CI-010, CI-042).
- `custom_components/{DOMAIN}/infrastructure/` imports the domain and third-party libraries and never imports the application layer or any platform file (CI-010).
- `custom_components/{DOMAIN}/application/` imports the domain and the infrastructure and never imports an entity platform, `entity.py` or `config_flow.py` (CI-010).
- The platform files `config_flow.py`, `entity.py` and each `<platform>.py` form the presentation layer and import the application layer, the domain and the platform framework only.
- `__init__.py`, `coordinator.py` and `services.py` form the application surface that the platform calls, and they never import the presentation layer.
- `tests/` mirrors the source layout, and a test file is named after the module it tests with the prefix `test_` (CI-011).
- `docs/` holds the requirements and instruction documents and is excluded from linting.

```mermaid
flowchart LR
    PRES["Presentation layer<br/>config_flow, entity, platforms"] --> APP["Application layer<br/>setup, coordinator, services, application package"]
    APP --> DOM["Domain layer<br/>models, errors, ports, validation"]
    APP --> INF["Infrastructure layer<br/>adapter, mapper, cipher"]
    INF --> DOM
    INF --> LIB["{DEVICE-LIB}"]
```

The diagram shows the allowed dependency direction: the presentation layer depends on the application layer, the application layer depends on the domain and infrastructure layers, the infrastructure layer depends on the domain, and only the infrastructure layer reaches the device library.

> Assumption: The data mapper lives in the infrastructure layer as `infrastructure/mapper.py`, following the module specifications of the technical requirements, while the layer architecture requirements list a data mapper under the application layer, and the difference is recorded as OPEN-02.

### Component Implementation Map

The map lists every component in build order, and the procedures in Implementation Procedures follow the same order. Inputs and outputs are given inside the Responsibility cell.

| Component | Responsibility | Dependencies | Order |
| --- | --- | --- | --- |
| IU-01 Repository scaffold | Provides project files, tool configuration and the manifest skeleton, with no inputs and the buildable empty package as output | None | 1 |
| IU-02 Domain layer | Provides models, errors, port contracts and host validation, with raw user text in and validated values or domain errors out | IU-01 | 2 |
| IU-03 Secret protection | Encrypts and decrypts the stored secret and rotates keys, with plaintext in and tagged ciphertext out | IU-02 | 3 |
| IU-04 Infrastructure adapter | Calls the device library with a timeout, translates exceptions and maps hostile payloads, with library calls in and domain models out | IU-02 | 4 |
| IU-05 Factory, onboarding and audit | Builds the adapter, probes a device before setup and writes audit records, with host and secret in and an identity out | IU-02, IU-03, IU-04 | 5 |
| IU-06 Coordinator module | Polls once per interval, backs off on failure and publishes one immutable snapshot, with the port in and a snapshot out | IU-02, IU-04, IU-05 | 6 |
| IU-07 Service and action module | Registers administrator-only actions and runs them, with validated action calls in and outcomes out | IU-03, IU-05 | 7 |
| IU-08 Diagnostics and repair issues | Produces a redacted support bundle and raises repair issues, with runtime metadata in and redacted JSON out | IU-06 | 8 |
| IU-09 Config flow | Collects, validates and probes user input and handles reauthentication, reconfiguration and options, with form input in and a config entry out | IU-03, IU-05 | 9 |
| IU-10 Setup module | Runs setup, unload and removal per config entry and wires the layers, with a config entry in and runtime data out | IU-03, IU-05, IU-06, IU-07, IU-08, IU-09 | 10 |
| IU-11 Entity base and platforms | Translates the shared snapshot into entity states, with the snapshot in and states out | IU-06, IU-10 | 11 |
| IU-12 Strings and assets | Provides translated strings, icons, brand assets and user documentation, with keys in and text out | IU-07 to IU-11 | 12 |
| IU-13 Test suite and architecture checks | Proves behaviour and layer rules, with the source tree in and a pass or fail result out | IU-01 to IU-12 | 13 |
| IU-14 Pipeline and gates | Runs lint, type, test, validation and security gates and builds provenance, with a commit in and a verdict plus artefacts out | IU-13 | 14 |
| IU-15 Release and operations | Publishes a verified release, runs rehearsals and operates the integration, with a tag in and a published release out | IU-14 | 15 |

## Implementation Procedures

This section holds the ordered, executable build instructions. Procedures run in the unit order IU-01 to IU-15, and each unit uses only what earlier units built, including its tests, so a developer can build and check the integration one unit at a time. Every procedure states a goal, preconditions, numbered actions, a verification check, an expected outcome and the failure path. Units IU-01 to IU-13 change only files in the repository and roll back by reverting the commit, while IU-14 and IU-15 change shared state and name their rollback points. When a verification check does not show the expected result, stop, run the stated first diagnostic and do not start the next unit.

### Component Implementation Steps

Commands run from the repository root with the environment of ENV-1 activated. File paths are relative to the repository root, and `{PACKAGE}` abbreviates `custom_components/{DOMAIN}`. Each source file is shown whole, because a partial excerpt would leave a design decision open, and the tests of each unit are described by behaviour with one sample test. The platform loads the config flow module before it sets up any entry, so the config flow is built before the setup module (Home Assistant, "Config flow", 2026, https://developers.home-assistant.io/docs/config_entries_config_flow_handler/).

**Procedure IU-01: scaffold the repository and tooling.**

**Goal.** IU-01 creates the buildable empty package with strict tooling, so every later unit is checked from its first commit (CI-011, CI-048 to CI-054).

**Preconditions.** ENV-1 and ENV-2 passed.

1. Create the directories `{PACKAGE}/application`, `{PACKAGE}/domain`, `{PACKAGE}/infrastructure`, `{PACKAGE}/translations`, `{PACKAGE}/brand`, `tests` and `docs` with `mkdir -p`.
2. Create an `__init__.py` file in `{PACKAGE}` and in each layer directory, each holding only a one-line docstring until IU-10 fills the package file (CI-028).
3. Create no `__init__.py` file in `custom_components/`, because the directory is a namespace package.
4. Write `pyproject.toml` with the configuration below, which selects the Ruff rules of CI-048 plus the asynchronous, security, simplification and docstring families.

```toml
[tool.ruff]
line-length = 88
target-version = "py314"
extend-exclude = ["docs", ".sbom-venv", "dist"]

[tool.ruff.lint]
select = ["E", "F", "I", "UP", "B", "ASYNC", "S", "SIM", "D"]
ignore = ["D203", "D213"]

[tool.ruff.lint.pydocstyle]
convention = "google"

[tool.ruff.lint.per-file-ignores]
"tests/*" = ["S101", "S105", "S106", "S104", "D"]

[tool.ruff.format]
quote-style = "double"
indent-style = "space"

[tool.mypy]
python_version = "3.14"
strict = true
explicit_package_bases = true
mypy_path = "."
```

5. Append the Pylint and pytest configuration below to `pyproject.toml`, which disables only the checks that the platform itself disables for callback signatures and abstract base methods.

```toml
[tool.pylint.main]
py-version = "3.14"
jobs = 2

[tool.pylint.basic]
good-names = ["CONFIG_SCHEMA"]

[tool.pylint."messages control"]
disable = [
    "abstract-method",
    "too-few-public-methods",
    "too-many-arguments",
    "too-many-instance-attributes",
    "too-many-positional-arguments",
    "unused-argument",
]

[tool.pytest.ini_options]
asyncio_mode = "auto"
asyncio_default_fixture_loop_scope = "function"
addopts = "-p no:respx --cov=custom_components.example_device --cov-branch --cov-report=term-missing"
pythonpath = ["."]
testpaths = ["tests"]
markers = [
    "security: security control tests",
    "perf: performance tests",
    "soak: long-running soak tests",
]

[tool.coverage.run]
branch = true
```

6. Write `{PACKAGE}/manifest.json` with the keys below in the sorted order that hassfest requires, setting `version` to the release version and replacing the example links with the real repository links (Home Assistant, "The integration manifest", 2026, https://developers.home-assistant.io/docs/creating_integration_manifest/).

```json
{
  "domain": "example_device",
  "name": "Example Device",
  "codeowners": ["@example-owner"],
  "config_flow": true,
  "dependencies": [],
  "documentation": "https://example.invalid/docs",
  "integration_type": "device",
  "iot_class": "local_polling",
  "issue_tracker": "https://example.invalid/issues",
  "loggers": ["custom_components.example_device"],
  "requirements": [],
  "version": "0.1.0"
}
```

7. Write `hacs.json` in the repository root as below, replacing {INTEGRATION-NAME} with the display name and {DOMAIN} with the integration domain, where `homeassistant` sets the minimum Home Assistant version and `zip_release` with `filename` makes the Marketplace install the attested release asset instead of the source tree (Home Assistant, "hacs.json", 2026, https://contributors.home-assistant.io/marketplace/reference/hacs-json/).

```json
{
  "name": "{INTEGRATION-NAME}",
  "homeassistant": "2026.11.0",
  "zip_release": true,
  "filename": "{DOMAIN}.zip"
}
```

8. Write `{PACKAGE}/const.py` with the shared constants below, because constants live in one module (CI-021), and leave `PLATFORMS` empty until IU-11 adds the first entity platform.

```python
"""Shared constants for the integration."""

from __future__ import annotations

from homeassistant.const import Platform

DOMAIN = "example_device"
PLATFORMS: list[Platform] = []

CONF_VERIFY_SSL = "verify_ssl"
OPT_SCAN_INTERVAL = "scan_interval"

DEFAULT_VERIFY_SSL = True
DEFAULT_SCAN_INTERVAL = 60
MIN_SCAN_INTERVAL = 30
MAX_SCAN_INTERVAL = 600
MAX_BACKOFF_SECONDS = 300
DEGRADED_AFTER_FAILURES = 3
CONFIG_ENTRY_MINOR_VERSION = 2

ISSUE_INSECURE_TRANSPORT = "insecure_transport"
```

**Verification check.** Run `ruff check . && ruff format --check . && mypy custom_components`.

**Expected outcome.** Ruff prints `All checks passed!`, the format check reports every file as already formatted, and mypy prints `Success: no issues found`.

**On failure.** Read the first finding, correct the file and re-run, and if hassfest later rejects the manifest keys, sort them with `domain` first, `name` second and the rest alphabetical.

**Procedure IU-02: implement the domain layer.**

**Goal.** IU-02 creates the pure models, errors, port contract, host validation and the shared test fixtures that every later unit depends on (FR-04, CI-010, CI-042, CI-060).

**Preconditions.** IU-01 passed and the package imports cleanly.

1. Create `{PACKAGE}/domain/errors.py` with one base class and one subclass per failure kind, as below.

```python
"""Domain errors raised across layer boundaries."""

from __future__ import annotations


class DeviceError(Exception):
    """Base class for every error raised by this integration."""


class CannotConnectError(DeviceError):
    """The device could not be reached or answered with unusable data."""


class InvalidAuthError(DeviceError):
    """The device rejected the stored credentials."""


class InvalidHostError(DeviceError):
    """The supplied host is not an acceptable device address."""


class SecretUnavailableError(DeviceError):
    """The stored secret cannot be decrypted (missing or wrong key)."""
```

2. Create `{PACKAGE}/domain/models.py` with frozen, slotted dataclasses so a published snapshot cannot be mutated (CI-014).

```python
"""Immutable domain models."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class DeviceIdentity:
    """Stable identity of one device."""

    serial: str
    model: str
    firmware: str


@dataclass(frozen=True, slots=True)
class DeviceSnapshot:
    """One published result of a refresh."""

    identity: DeviceIdentity
    temperature: float | None
```

3. Create `{PACKAGE}/domain/ports.py` with the protocol that the infrastructure adapter must implement (CI-042).

```python
"""Port contracts implemented by the infrastructure layer."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from .models import DeviceIdentity, DeviceSnapshot


class DevicePort(Protocol):
    """Contract for talking to one device."""

    async def async_get_identity(self) -> DeviceIdentity:
        """Return the identity of the device."""

    async def async_fetch(self) -> DeviceSnapshot:
        """Return the latest snapshot."""
```

4. Create `{PACKAGE}/domain/validation.py` with the module below, which rejects empty values, malformed names, loopback aliases such as `127.1` and `0x7f.1`, and reserved addresses (CI-060, SR-015).

```python
"""Pure validation rules for user supplied device addresses."""

from __future__ import annotations

import ipaddress
import re

from .errors import InvalidHostError

_HOSTNAME_RE = re.compile(
    r"^(?=.{1,253}$)([A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)"
    r"(\.[A-Za-z0-9]([A-Za-z0-9-]{0,61}[A-Za-z0-9])?)*$"
)
_NUMERIC_LABEL_RE = re.compile(r"^(0[xX][0-9A-Fa-f]*|[0-9]+)$")


def validate_host(raw: str) -> str:
    """Return a clean host name or address.

    Raises:
        InvalidHostError: If the value is empty, malformed, a loopback alias or a
            reserved address.
    """
    host = raw.strip()
    if not host:
        raise InvalidHostError("empty")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        lowered = host.lower().rstrip(".")
        if (
            not _HOSTNAME_RE.match(host)
            or lowered == "localhost"
            or lowered.endswith(".localhost")
            or _NUMERIC_LABEL_RE.match(lowered.rsplit(".", 1)[-1])
        ):
            raise InvalidHostError("format") from None
        return host
    if (
        address.is_loopback
        or address.is_unspecified
        or address.is_multicast
        or address.is_link_local
        or address.is_reserved
    ):
        raise InvalidHostError("forbidden")
    return str(address)
```

5. Confirm that no file under `{PACKAGE}/domain/` imports `homeassistant`, the device library or any other layer.
6. Create `tests/__init__.py` with a docstring and `tests/conftest.py` with the shared fixtures below, which mock the device library where the adapter imports it, provide a port double and a stored entry, and import the credentials module only when the entry fixture runs, so this file loads before IU-03 exists (Home Assistant, "Writing tests", 2026, https://contributors.home-assistant.io/core/development/tests/).

```python
"""Shared fixtures."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.const import CONF_HOST, CONF_PASSWORD
from pytest_homeassistant.common import MockConfigEntry

from custom_components.example_device.const import (
    CONF_VERIFY_SSL,
    CONFIG_ENTRY_MINOR_VERSION,
    DOMAIN,
)
from custom_components.example_device.domain.models import (
    DeviceIdentity,
    DeviceSnapshot,
)

if TYPE_CHECKING:
    from collections.abc import Generator

    from homeassistant.core import HomeAssistant

PAYLOAD = {"serial": "EX123", "model": "Example", "firmware": "1.0", "temp": 21.5}
SNAPSHOT = DeviceSnapshot(
    identity=DeviceIdentity(serial="EX123", model="Example", firmware="1.0"),
    temperature=21.5,
)


@pytest.fixture
def mock_client() -> Generator[MagicMock]:
    """Patch the device library client where the adapter imports it."""
    with patch(
        "custom_components.example_device.infrastructure.adapter.LibClient",
        autospec=True,
    ) as client_cls:
        client = client_cls.return_value
        client.get_status = AsyncMock(return_value=dict(PAYLOAD))
        yield client


@pytest.fixture
def mock_setup_entry() -> Generator[AsyncMock]:
    """Skip the real setup when only the flow is under test."""
    with patch(
        "custom_components.example_device.async_setup_entry",
        return_value=True,
        create=True,
    ) as setup:
        yield setup


@pytest.fixture
def fake_port() -> MagicMock:
    """A domain port double that answers with one fixed snapshot."""
    port = MagicMock()
    port.async_fetch = AsyncMock(return_value=SNAPSHOT)
    port.async_get_identity = AsyncMock(return_value=SNAPSHOT.identity)
    return port


@pytest.fixture
async def mock_entry(hass: HomeAssistant) -> MockConfigEntry:
    """A config entry whose secret is stored encrypted."""
    from custom_components.example_device.application.credentials import (
        async_encrypt_secret,
    )

    return MockConfigEntry(
        domain=DOMAIN,
        minor_version=CONFIG_ENTRY_MINOR_VERSION,
        unique_id="EX123",
        title="Example EX123",
        data={
            CONF_HOST: "device.example.invalid",
            CONF_VERIFY_SSL: True,
            CONF_PASSWORD: await async_encrypt_secret(hass, "example-secret"),
        },
    )
```

7. Create `tests/test_validation.py` with the parametrised host tests below.

```python
"""Host validation tests."""

from __future__ import annotations

import pytest

from custom_components.example_device.domain.errors import InvalidHostError
from custom_components.example_device.domain.validation import validate_host


@pytest.mark.parametrize("host", ["", "localhost", "127.1", "::1", "0.0.0.0", "a_b"])  # noqa: S104
def test_validate_host_rejects(host: str) -> None:
    """Unsafe or malformed hosts raise the domain error."""
    with pytest.raises(InvalidHostError):
        validate_host(host)


@pytest.mark.parametrize("host", ["192.168.1.2", "device.example.invalid"])
def test_validate_host_accepts(host: str) -> None:
    """Private addresses and plain names are accepted."""
    assert validate_host(host) == host
```

**Verification check.** Run `pytest tests/test_validation.py --no-cov`.

**Expected outcome.** Every host test passes, rejecting `""`, `localhost`, `127.1`, `::1`, `0.0.0.0` and `a_b` and accepting `192.168.1.2` and `device.example.invalid`, and the summary shows no `failed` or `error`.

**On failure.** Fix the rule that accepted a forbidden value, because a loopback alias that reaches the network is a server-side request forgery path (OWASP API7:2023).

**Procedure IU-03: implement secret protection.**

**Goal.** IU-03 stores the device secret only as authenticated ciphertext with the keys in a separate private store and supports rotation and destruction (SR-001, SR-004, SR-005, SR-020).

**Preconditions.** IU-02 passed. The `cryptography` package ships with the platform, so it is not listed in the manifest requirements (Home Assistant, "Core project metadata", 2026, https://raw.githubusercontent.com/home-assistant/core/2026.11.3/pyproject.toml).

1. Create `{PACKAGE}/infrastructure/cipher.py` with the module below, which encrypts with the newest key, decrypts with any listed key, tags tokens with a version prefix and never exposes keys in `repr` (SR-024).

```python
"""Authenticated encryption of stored secrets with key rotation."""

from __future__ import annotations

from typing import TYPE_CHECKING

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from ..domain.errors import SecretUnavailableError

if TYPE_CHECKING:
    from collections.abc import Sequence

PREFIX = "enc:v1:"


def generate_key() -> str:
    """Return a new random key (URL-safe base64, 256 bits)."""
    return Fernet.generate_key().decode()


def is_encrypted(value: str) -> bool:
    """Return True when the value is a token produced by SecretCipher."""
    return value.startswith(PREFIX)


class SecretCipher:
    """Encrypt with the newest key and decrypt with any listed key."""

    def __init__(self, keys: Sequence[str]) -> None:
        """Create a cipher; the first key is the newest."""
        try:
            self._multi = MultiFernet([Fernet(key.encode()) for key in keys])
        except ValueError as exc:
            raise SecretUnavailableError from exc

    def __repr__(self) -> str:
        """Return a representation that excludes the keys."""
        return "SecretCipher()"

    def encrypt(self, plaintext: str) -> str:
        """Return the tagged ciphertext of the plaintext."""
        return PREFIX + self._multi.encrypt(plaintext.encode()).decode()

    def decrypt(self, token: str) -> str:
        """Return the plaintext, raising SecretUnavailableError on any failure."""
        if not is_encrypted(token):
            raise SecretUnavailableError
        try:
            return self._multi.decrypt(token.removeprefix(PREFIX).encode()).decode()
        except (InvalidToken, ValueError) as exc:
            raise SecretUnavailableError from exc

    def rotate(self, token: str) -> str:
        """Return the token re-encrypted with the newest key."""
        if not is_encrypted(token):
            raise SecretUnavailableError
        try:
            fresh = self._multi.rotate(token.removeprefix(PREFIX).encode())
        except (InvalidToken, ValueError) as exc:
            raise SecretUnavailableError from exc
        return PREFIX + fresh.decode()
```

2. Create `{PACKAGE}/application/credentials.py` with the key vault below, whose loader never creates a key when decrypting so a lost key surfaces as a reauthentication request instead of silent data loss (SR-020).

```python
"""Encrypted storage of the device secret.

The ciphertext lives in the config entry; the keys live in a separate private
store file. The secret is decrypted only when a client is built.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_PASSWORD
from homeassistant.helpers.storage import Store
from homeassistant.util.hass_dict import HassKey

from ..domain.errors import SecretUnavailableError
from ..infrastructure.cipher import SecretCipher, generate_key

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

DOMAIN = "example_device"
STORAGE_KEY = "example_device.key"
STORAGE_VERSION = 1
ROTATION_MAX_AGE = timedelta(days=365)


@dataclass
class _Vault:
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    cipher: SecretCipher | None = None
    keys: list[str] = field(default_factory=list)


_VAULT: HassKey[_Vault] = HassKey("example_device_vault")


def _store(hass: HomeAssistant) -> Store[dict[str, Any]]:
    return Store(hass, STORAGE_VERSION, STORAGE_KEY, private=True)


def _valid_keys(data: object) -> list[str]:
    keys = data.get("keys") if isinstance(data, dict) else None
    if not isinstance(keys, list) or not all(isinstance(k, str) and k for k in keys):
        return []
    return list(keys)


async def _async_load(hass: HomeAssistant, vault: _Vault, *, create: bool) -> None:
    if vault.cipher is not None:
        return
    store = _store(hass)
    keys = _valid_keys(await store.async_load())
    if not keys:
        if not create:
            raise SecretUnavailableError
        keys = [generate_key()]
        await store.async_save(
            {"keys": keys, "rotated_at": datetime.now(UTC).isoformat()}
        )
    vault.cipher = SecretCipher(keys)
    vault.keys = keys


async def async_encrypt_secret(hass: HomeAssistant, secret: str) -> str:
    """Encrypt a secret for storage, creating the key on first use."""
    vault = hass.data.setdefault(_VAULT, _Vault())
    async with vault.lock:
        await _async_load(hass, vault, create=True)
        assert vault.cipher is not None  # noqa: S101
        return vault.cipher.encrypt(secret)


async def async_decrypt_secret(hass: HomeAssistant, stored: str) -> str:
    """Decrypt a stored secret; never creates a key.

    Raises:
        SecretUnavailableError: If the key is missing or the token is invalid.
    """
    vault = hass.data.setdefault(_VAULT, _Vault())
    async with vault.lock:
        await _async_load(hass, vault, create=False)
        assert vault.cipher is not None  # noqa: S101
        return vault.cipher.decrypt(stored)


async def async_rotate_key(hass: HomeAssistant) -> None:
    """Add a new key, re-encrypt every entry, then retire the old keys.

    The store lists the new key first and keeps the old ones until every entry
    is re-encrypted, so an interruption never makes a stored secret unreadable.
    """
    vault = hass.data.setdefault(_VAULT, _Vault())
    async with vault.lock:
        await _async_load(hass, vault, create=False)
        newest = generate_key()
        keys = [newest, *vault.keys]
        store = _store(hass)
        await store.async_save(
            {"keys": keys, "rotated_at": datetime.now(UTC).isoformat()}
        )
        vault.cipher = SecretCipher(keys)
        for entry in hass.config_entries.async_entries(DOMAIN):
            stored = entry.data.get(CONF_PASSWORD, "")
            hass.config_entries.async_update_entry(
                entry,
                data={**entry.data, CONF_PASSWORD: vault.cipher.rotate(stored)},
            )
        await store.async_save(
            {"keys": [newest], "rotated_at": datetime.now(UTC).isoformat()}
        )
        vault.cipher = SecretCipher([newest])
        vault.keys = [newest]


async def async_rotation_due(hass: HomeAssistant) -> bool:
    """Return True when the newest key is older than the rotation interval."""
    data = await _store(hass).async_load()
    stamp = data.get("rotated_at") if isinstance(data, dict) else None
    if not isinstance(stamp, str):
        return False
    try:
        return datetime.now(UTC) - datetime.fromisoformat(stamp) > ROTATION_MAX_AGE
    except ValueError:
        return False


async def async_remove_key(hass: HomeAssistant) -> None:
    """Destroy the key store once no entry needs it any more."""
    vault = hass.data.setdefault(_VAULT, _Vault())
    async with vault.lock:
        vault.cipher = None
        vault.keys = []
        await _store(hass).async_remove()
```

3. Keep the two saves in `async_rotate_key` in the order shown, which writes the new key ahead of the old ones, re-encrypts every entry and only then retires the old keys, so an interruption never leaves a secret unreadable (SR-004).
4. Create `tests/test_credentials.py` with tests for the round trip, tampering, the repr, untagged and invalid tokens, rotation, rotation without a key, reloading keys from the store and the rotation due check, starting from the sample below.

```python
async def test_rotation_reencrypts_and_retires_old_keys(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """After rotation the entry holds a new token and one key remains."""
    mock_entry.add_to_hass(hass)
    old_token = mock_entry.data[CONF_PASSWORD]
    await credentials.async_rotate_key(hass)
    assert mock_entry.data[CONF_PASSWORD] != old_token
    stored = mock_entry.data[CONF_PASSWORD]
    assert await credentials.async_decrypt_secret(hass, stored) == SECRET
    saved: Any = await _store(hass).async_load()
    assert len(saved["keys"]) == 1
    assert await credentials.async_rotation_due(hass) is False
```

**Verification check.** Run `pytest tests/test_credentials.py --no-cov`.

**Expected outcome.** Every test passes, and after rotation the store lists exactly one key and the entry decrypts to the original secret.

**On failure.** If a rotation test leaves two keys, re-read the order of the two saves in step 3.

> Assumption: The platform storage registry protects the private store file with permissions equivalent to those it applies to stored login credentials, so the key store is a separate file but not a separate trust zone, and the security architecture requirements ask that any gap be treated as a finding against SR-001 (OPEN-03).

**Procedure IU-04: implement the infrastructure adapter.**

**Goal.** IU-04 turns the device library into the domain port with a timeout, classified errors and bounded mapping of hostile payloads (FR-02, SR-002, SR-015, CI-065).

**Preconditions.** IU-02 passed, `{DEVICE-LIB}` is pinned in `manifest.json` under `requirements` with an exact version, and its licence and advisories were reviewed (SEC-10).

1. Create `{PACKAGE}/infrastructure/mapper.py` with the module below, whose pure functions accept a payload dictionary and return domain models, so only known fields reach the domain (CI-065).

```python
"""Pure mapping of untrusted device payloads into domain models."""

from __future__ import annotations

import math
from typing import Any

from ..domain.errors import CannotConnectError
from ..domain.models import DeviceIdentity, DeviceSnapshot

MAX_TEXT_LENGTH = 64
MIN_TEMPERATURE = -100.0
MAX_TEMPERATURE = 1000.0


def _text(payload: dict[str, Any], key: str) -> str:
    value = payload.get(key)
    if not isinstance(value, str) or not 0 < len(value) <= MAX_TEXT_LENGTH:
        raise CannotConnectError
    return value


def _temperature(payload: dict[str, Any]) -> float | None:
    raw = payload.get("temp")
    if isinstance(raw, bool) or not isinstance(raw, int | float):
        return None
    value = float(raw)
    if not math.isfinite(value) or not MIN_TEMPERATURE <= value <= MAX_TEMPERATURE:
        return None
    return value


def map_identity(payload: dict[str, Any]) -> DeviceIdentity:
    """Map a payload to an identity or raise CannotConnectError."""
    return DeviceIdentity(
        serial=_text(payload, "serial"),
        model=_text(payload, "model"),
        firmware=_text(payload, "firmware"),
    )


def map_snapshot(payload: dict[str, Any]) -> DeviceSnapshot:
    """Map a payload to a snapshot; an unusable reading becomes None."""
    return DeviceSnapshot(
        identity=map_identity(payload), temperature=_temperature(payload)
    )
```

2. Create `{PACKAGE}/infrastructure/adapter.py` with the module below, which applies a hard timeout well below the poll interval, translates every library exception into one domain error and passes the certificate verification flag to the library so the transport check stays on by default (CI-016, SR-002).

```python
"""Adapter that turns the device library into the domain port."""

from __future__ import annotations

import asyncio
from typing import Any

from example_lib import LibAuthError, LibClient, LibConnectionError

from ..domain.errors import CannotConnectError, InvalidAuthError
from ..domain.models import DeviceIdentity, DeviceSnapshot
from .mapper import map_identity, map_snapshot

CALL_TIMEOUT_SECONDS = 10


class DeviceAdapter:
    """Implement DevicePort on top of the device library."""

    def __init__(self, client: LibClient) -> None:
        """Wrap one library client."""
        self._client = client

    async def _async_payload(self) -> dict[str, Any]:
        try:
            async with asyncio.timeout(CALL_TIMEOUT_SECONDS):
                payload = await self._client.get_status()
        except LibAuthError as exc:
            raise InvalidAuthError from exc
        except (LibConnectionError, TimeoutError) as exc:
            raise CannotConnectError from exc
        if not isinstance(payload, dict):
            raise CannotConnectError
        return payload

    async def async_get_identity(self) -> DeviceIdentity:
        """Return the identity of the device."""
        return map_identity(await self._async_payload())

    async def async_fetch(self) -> DeviceSnapshot:
        """Return the latest snapshot."""
        return map_snapshot(await self._async_payload())


def build_adapter(host: str, token: str, *, verify_ssl: bool) -> DeviceAdapter:
    """Return an adapter around a new library client."""
    return DeviceAdapter(LibClient(host, token, verify_ssl=verify_ssl))
```

3. Wrap any blocking call of a synchronous library with `hass.async_add_executor_job` in the application layer and never in the adapter, and prefer an asynchronous library (Home Assistant, "Blocking operations", 2026, https://contributors.home-assistant.io/core/internals/blocking-operations/).
4. Create `tests/test_mapper.py` with tests for a valid payload, each missing identity field, non-mapping, empty, over-long and wrong-type payloads, and non-finite, boolean, text and out-of-range readings.

**Verification check.** Run `pytest tests/test_mapper.py --no-cov`.

**Expected outcome.** Hostile payloads raise `CannotConnectError`, unusable readings become unknown, and no test reaches the network.

**On failure.** Add the failing payload to the fixed corpus in `tests/fixtures/payloads/` and tighten the mapper until the test passes.

**Procedure IU-05: implement the factory, the onboarding use case and the audit helper.**

**Goal.** IU-05 builds the adapter from configuration, validates a device before anything is stored and records privileged events without secrets (SR-019, SR-022, CI-071).

**Preconditions.** IU-03 and IU-04 passed.

1. Create `{PACKAGE}/application/factory.py` with the module below, which is the only place the application layer constructs an adapter (CI-042).

```python
"""Composition helper that builds the device adapter from configuration."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..infrastructure.adapter import build_adapter

if TYPE_CHECKING:
    from ..domain.ports import DevicePort


def create_adapter(host: str, token: str, *, verify_ssl: bool) -> DevicePort:
    """Return the device adapter for one host."""
    return build_adapter(host, token, verify_ssl=verify_ssl)
```

2. Create `{PACKAGE}/application/onboarding.py` with the use case below, which validates the host, connects, authenticates and returns the identity before any storage happens (FR-01).

```python
"""Use case: validate a device before the setup flow stores anything."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..domain.validation import validate_host
from .factory import create_adapter

if TYPE_CHECKING:
    from ..domain.models import DeviceIdentity


async def async_probe_device(
    host: str, secret: str, *, verify_ssl: bool
) -> DeviceIdentity:
    """Validate the host, connect and authenticate, then return the identity.

    Raises:
        DeviceError: Any domain error describing why the device cannot be used.
    """
    adapter = create_adapter(validate_host(host), secret, verify_ssl=verify_ssl)
    return await adapter.async_get_identity()
```

3. Create `{PACKAGE}/application/audit.py` with the helper below, which logs the event name, the outcome and the entry identifier on a dedicated logger and has no parameter that can carry a secret (SR-008, SR-022).

```python
"""Audit records for privileged actions; never carries secret values."""

from __future__ import annotations

import logging

AUDIT_LOGGER = logging.getLogger("custom_components.example_device.audit")


def audit(event: str, outcome: str, entry_id: str | None = None) -> None:
    """Write one audit record with the event name, outcome and source entry."""
    AUDIT_LOGGER.info(
        "audit event=%s outcome=%s entry=%s", event, outcome, entry_id or "-"
    )
```

4. Create `tests/test_onboarding.py` with tests for a successful probe, rejected credentials, a loopback host that never reaches the adapter and an audit record that carries only the event, the outcome and the entry.

**Verification check.** Run `pytest tests/test_onboarding.py --no-cov`.

**Expected outcome.** Every test passes and the captured log contains `audit event=setup outcome=success entry=` followed by the entry identifier.

**On failure.** Remove any argument that could carry sensitive data from the audit call sites and re-run.

**Procedure IU-06: implement the coordinator module.**

**Goal.** IU-06 polls once per interval, backs off with jitter on failure and publishes one immutable snapshot that all entities share (FR-02, FR-03, FR-08, PERF-01 to PERF-03).

**Preconditions.** IU-04 and IU-05 passed.

1. Create `{PACKAGE}/coordinator.py` with the module below, which passes `config_entry` and `always_update=False` so listeners run only when the snapshot changed (Home Assistant, "Fetching data", 2026, https://developers.home-assistant.io/docs/integration_fetching_data/).
2. Keep the mapping in `_async_update_data`, which turns an authentication failure into `ConfigEntryAuthFailed` so reauthentication starts and every other domain error into `UpdateFailed` so entities become unavailable.
3. Keep the back-off in `_register_failure`, which doubles the interval per failure up to 300 seconds, adds up to 10 percent jitter and logs one warning when three consecutive failures are reached (OPS-03).
4. Never log inside the update method before raising, because the coordinator already logs the first failure and the recovery once (Home Assistant, "Log once when unavailable", 2026, https://contributors.home-assistant.io/core/quality-scale/log-when-unavailable/).

```python
"""Data update coordinator publishing one immutable snapshot per refresh."""

from __future__ import annotations

import logging
import random
import time
from datetime import timedelta
from typing import TYPE_CHECKING

from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)

from .application.audit import audit
from .const import (
    DEFAULT_SCAN_INTERVAL,
    DEGRADED_AFTER_FAILURES,
    DOMAIN,
    MAX_BACKOFF_SECONDS,
    OPT_SCAN_INTERVAL,
)
from .domain.errors import DeviceError, InvalidAuthError
from .domain.models import DeviceSnapshot

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .domain.ports import DevicePort

_LOGGER = logging.getLogger(__name__)

type ExampleConfigEntry = ConfigEntry[ExampleCoordinator]


class ExampleCoordinator(DataUpdateCoordinator[DeviceSnapshot]):
    """Refresh the device and publish one shared snapshot."""

    config_entry: ExampleConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: ExampleConfigEntry, client: DevicePort
    ) -> None:
        """Create the coordinator."""
        self._base = int(entry.options.get(OPT_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN}_{entry.entry_id}",
            update_interval=timedelta(seconds=self._base),
            always_update=False,
        )
        self.client = client
        self.consecutive_failures = 0
        self.last_refresh_seconds: float | None = None

    async def _async_update_data(self) -> DeviceSnapshot:
        started = time.monotonic()
        try:
            snapshot = await self.client.async_fetch()
        except InvalidAuthError as exc:
            audit("authentication", "failure", self.config_entry.entry_id)
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN, translation_key="invalid_auth"
            ) from exc
        except DeviceError as exc:
            self._register_failure()
            raise UpdateFailed(
                translation_domain=DOMAIN, translation_key="cannot_connect"
            ) from exc
        self.last_refresh_seconds = time.monotonic() - started
        self.consecutive_failures = 0
        self.update_interval = timedelta(seconds=self._base)
        return snapshot

    def _register_failure(self) -> None:
        self.consecutive_failures += 1
        if self.consecutive_failures == DEGRADED_AFTER_FAILURES:
            _LOGGER.warning(
                "The device has not answered for %d consecutive refreshes",
                DEGRADED_AFTER_FAILURES,
            )
        backoff = min(self._base * 2**self.consecutive_failures, MAX_BACKOFF_SECONDS)
        jitter = random.uniform(0, backoff * 0.1)  # noqa: S311
        self.update_interval = timedelta(seconds=max(self._base, backoff + jitter))
```

5. Create `tests/test_coordinator.py` against the port double with tests for a successful refresh, back-off growth and reset, the single warning at three failures and the authentication exception, starting from the sample below.

```python
async def test_failures_back_off_and_recovery_resets(
    coordinator: ExampleCoordinator, fake_port: MagicMock
) -> None:
    """Failures grow the interval and make the update fail; success resets it."""
    await coordinator.async_refresh()
    fake_port.async_fetch.side_effect = CannotConnectError
    await coordinator.async_refresh()
    assert coordinator.last_update_success is False
    assert coordinator.consecutive_failures == 1
    assert coordinator.update_interval > timedelta(seconds=DEFAULT_SCAN_INTERVAL)
    fake_port.async_fetch.side_effect = None
    await coordinator.async_refresh()
    assert coordinator.last_update_success is True
    assert coordinator.update_interval == timedelta(seconds=DEFAULT_SCAN_INTERVAL)
```

**Verification check.** Run `pytest tests/test_coordinator.py --no-cov`.

**Expected outcome.** Every test passes, a failure makes `last_update_success` False and lengthens the interval, and a later success restores the base interval.

**On failure.** If the interval does not grow, confirm `_register_failure` runs on the `DeviceError` branch.

**Procedure IU-07: implement the service and action module.**

**Goal.** IU-07 registers administrator-only actions that raise translated errors and write audit records (FR-04, SR-017, SR-018, SR-019).

**Preconditions.** IU-03 and IU-05 passed.

1. Create `{PACKAGE}/services.py` with the module below, which registers each action with `async_register_admin_service` from `homeassistant.helpers.service` so the platform rejects non-administrators before the handler runs (Home Assistant, "action-setup", 2026, https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/).
2. Raise `HomeAssistantError` or `ServiceValidationError` with `translation_domain` and `translation_key` from every handler and write an audit record for state-changing actions.
3. Call `async_register_actions` once from `async_setup` in IU-10 and never from `async_setup_entry`, so actions are registered when the integration loads.

```python
"""Integration-wide actions."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.service import async_register_admin_service

from .application.audit import audit
from .application.credentials import async_rotate_key
from .const import DOMAIN
from .domain.errors import SecretUnavailableError

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant, ServiceCall

    from .coordinator import ExampleConfigEntry

SERVICE_REFRESH_NOW = "refresh_now"
SERVICE_ROTATE_KEY = "rotate_secret_key"


async def _async_refresh_now(call: ServiceCall) -> None:
    entries: list[ExampleConfigEntry] = call.hass.config_entries.async_loaded_entries(
        DOMAIN
    )
    if not entries:
        raise HomeAssistantError(translation_domain=DOMAIN, translation_key="no_device")
    for entry in entries:
        await entry.runtime_data.async_request_refresh()


async def _async_rotate_key(call: ServiceCall) -> None:
    try:
        await async_rotate_key(call.hass)
    except SecretUnavailableError as exc:
        audit("key_rotation", "failure")
        raise HomeAssistantError(
            translation_domain=DOMAIN, translation_key="secret_unavailable"
        ) from exc
    audit("key_rotation", "success")


def async_register_actions(hass: HomeAssistant) -> None:
    """Register the actions; both are restricted to administrators."""
    async_register_admin_service(hass, DOMAIN, SERVICE_REFRESH_NOW, _async_refresh_now)
    async_register_admin_service(hass, DOMAIN, SERVICE_ROTATE_KEY, _async_rotate_key)
```

4. Write `{PACKAGE}/services.yaml` with one top-level key per action and a field list with selectors for every parameter, so the platform renders each action in the UI.
5. Coalesce repeated state-changing calls by ignoring a repeat inside a cooldown window, which limits resource use (T4, API4:2023).
6. Create `tests/test_services.py` with tests for administrator-only access, the translated error without a device, the translated error without a key store and a rotation that keeps the secret readable and logs no secret, starting from the sample below.

```python
@pytest.mark.parametrize("action", ["refresh_now", "rotate_secret_key"])
async def test_actions_are_admin_only(
    hass: HomeAssistant, hass_read_only_user: User, action: str
) -> None:
    """A non-administrator cannot call an action."""
    async_register_actions(hass)
    with pytest.raises(Unauthorized):
        await hass.services.async_call(
            DOMAIN,
            action,
            blocking=True,
            context=Context(user_id=hass_read_only_user.id),
        )
```

**Verification check.** Run `pytest tests/test_services.py --no-cov`.

**Expected outcome.** A read-only user receives `Unauthorized` for each action and the key rotation action logs `audit event=key_rotation outcome=success` without any secret.

**On failure.** If a non-administrator can call an action, register it with `async_register_admin_service` and re-run.

**Procedure IU-08: implement diagnostics and repair issues.**

**Goal.** IU-08 produces a redacted support bundle and raises a repair issue when a user can fix a security-relevant condition (FR-06, SR-002, SR-007, SR-008, SR-024).

**Preconditions.** IU-06 passed.

1. Create `{PACKAGE}/diagnostics.py` with the module below, whose `TO_REDACT` set contains the secret, the host, the unique identifier and the title, and which adds the coordinator statistics so refresh behaviour is visible without any identifying data (OPS-03).

```python
"""Redacted diagnostics."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST, CONF_PASSWORD

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .coordinator import ExampleConfigEntry

TO_REDACT = {CONF_PASSWORD, CONF_HOST, "unique_id", "title"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ExampleConfigEntry
) -> dict[str, Any]:
    """Return counts and capabilities without identifying data."""
    coordinator = entry.runtime_data
    snapshot = coordinator.data
    return {
        "entry": async_redact_data(
            {
                "data": dict(entry.data),
                "options": dict(entry.options),
                "unique_id": entry.unique_id,
                "title": entry.title,
            },
            TO_REDACT,
        ),
        "model": snapshot.identity.model,
        "firmware": snapshot.identity.firmware,
        "last_update_success": coordinator.last_update_success,
        "last_refresh_seconds": coordinator.last_refresh_seconds,
        "consecutive_failures": coordinator.consecutive_failures,
        "update_interval_seconds": (
            coordinator.update_interval.total_seconds()
            if coordinator.update_interval
            else None
        ),
    }
```

2. Create `{PACKAGE}/application/issues.py` with the module below, which warns while certificate verification is off and removes the warning when it is turned back on, and call it from `async_setup_entry` in IU-10 (SR-002).

```python
"""Repair issues that a user can act on."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.helpers import issue_registry as ir

from ..const import (
    CONF_VERIFY_SSL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    ISSUE_INSECURE_TRANSPORT,
)

if TYPE_CHECKING:
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant


def sync_transport_issue(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Raise a repair issue while certificate verification is switched off."""
    issue_id = f"{ISSUE_INSECURE_TRANSPORT}_{entry.entry_id}"
    if entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL):
        ir.async_delete_issue(hass, DOMAIN, issue_id)
        return
    ir.async_create_issue(
        hass,
        DOMAIN,
        issue_id,
        is_fixable=False,
        severity=ir.IssueSeverity.WARNING,
        translation_key=ISSUE_INSECURE_TRANSPORT,
        config_entry_id=entry.entry_id,
    )
```

3. Pass `config_entry_id` to every issue so it is hidden while the entry is disabled and deleted when the entry is removed, and never delete issues on unload (Home Assistant, "Config entries", 2026, https://contributors.home-assistant.io/core/integrations/config-entries/).
4. Review the diagnostics output by hand once, because data from a library often holds more than expected.
5. Create `tests/test_diagnostics.py` with a test that the dump holds no secret, ciphertext, host or serial and a parametrised test that the issue exists only while verification is off, starting from the sample below.

```python
async def test_diagnostics_redact_identifying_data(
    hass: HomeAssistant, mock_entry: MockConfigEntry, fake_port: MagicMock
) -> None:
    """The dump holds statistics and no secret, ciphertext, host or serial."""
    mock_entry.add_to_hass(hass)
    coordinator = ExampleCoordinator(hass, mock_entry, fake_port)  # type: ignore[arg-type]
    await coordinator.async_refresh()
    mock_entry.runtime_data = coordinator
    dump = await async_get_config_entry_diagnostics(hass, mock_entry)  # type: ignore[arg-type]
    text = str(dump)
    assert dump["consecutive_failures"] == 0
    assert dump["update_interval_seconds"] == 60
    assert "example-secret" not in text
    assert mock_entry.data[CONF_PASSWORD] not in text
    assert "device.example.invalid" not in text
    assert "EX123" not in text
```

**Verification check.** Run `pytest tests/test_diagnostics.py --no-cov`.

**Expected outcome.** The diagnostics dump contains none of the secret, its ciphertext, the host or the serial, and the repair issue exists only while verification is off.

**On failure.** Add the leaking key to `TO_REDACT` or remove it from the output, and re-run.

**Procedure IU-09: implement the config flow.**

**Goal.** IU-09 collects and verifies user input, creates exactly one entry per device and supports reauthentication, reconfiguration and options (FR-01, FR-05, SR-017, SR-018).

**Preconditions.** IU-03 and IU-05 passed.

1. Create `{PACKAGE}/config_flow.py` with the module below, whose schemas mark the secret with `probatio.Secret` so a validation error never prints it (Home Assistant, "Validating input", 2026, https://contributors.home-assistant.io/core/development/input-validation/).
2. Keep `async_step_user` as written, which probes the device with `async_probe_device`, sets the unique identifier from the device serial, aborts when it is already configured, stores the secret only through `async_encrypt_secret` and never echoes the submitted secret back into the form (PRIV-01, SR-020).
3. Keep `async_step_reauth` and `async_step_reauth_confirm` as written, which verify the new secret against the same device, abort when the identity differs and update the existing entry instead of creating a new one (Home Assistant, "Reauthentication and reconfiguration", 2026, https://contributors.home-assistant.io/core/integrations/reauth-reconfigure/).
4. Keep `async_step_reconfigure` as written, which asks for the secret again when the address changes and checks the identity, so a stored secret is never sent to a new address unprompted (T6).
5. Keep `ExampleOptionsFlow` on `OptionsFlowWithReload` with a polling interval bounded by `MIN_SCAN_INTERVAL` and `MAX_SCAN_INTERVAL`, so a change reloads the entry (Home Assistant, "Config entries", 2026, https://contributors.home-assistant.io/core/integrations/config-entries/).
6. Call `audit` on every privileged outcome of the flow and never pass the secret or the host to it (SR-019, SR-022).

```python
"""Config flow with setup, reauthentication, reconfiguration and options."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import probatio
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PASSWORD

from .application.audit import audit
from .application.credentials import async_encrypt_secret
from .application.onboarding import async_probe_device
from .const import (
    CONF_VERIFY_SSL,
    CONFIG_ENTRY_MINOR_VERSION,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
    OPT_SCAN_INTERVAL,
)
from .domain.errors import (
    CannotConnectError,
    DeviceError,
    InvalidAuthError,
    InvalidHostError,
)
from .domain.validation import validate_host

if TYPE_CHECKING:
    from collections.abc import Mapping


USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): str,
        probatio.Required(probatio.Secret(CONF_PASSWORD)): str,
        probatio.Required(CONF_VERIFY_SSL, default=DEFAULT_VERIFY_SSL): bool,
    }
)
REAUTH_SCHEMA = probatio.Schema(
    {probatio.Required(probatio.Secret(CONF_PASSWORD)): str}
)
RECONFIGURE_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_HOST): str,
        probatio.Required(probatio.Secret(CONF_PASSWORD)): str,
        probatio.Required(CONF_VERIFY_SSL): bool,
    }
)
OPTIONS_SCHEMA = probatio.Schema(
    {
        probatio.Required(OPT_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): (
            probatio.All(int, probatio.Range(MIN_SCAN_INTERVAL, MAX_SCAN_INTERVAL))
        ),
    }
)


def _error_key(exc: DeviceError) -> str:
    if isinstance(exc, InvalidHostError):
        return "invalid_host"
    if isinstance(exc, InvalidAuthError):
        return "invalid_auth"
    if isinstance(exc, CannotConnectError):
        return "cannot_connect"
    return "unknown"


class ExampleConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle the setup of one device."""

    VERSION = 1
    MINOR_VERSION = CONFIG_ENTRY_MINOR_VERSION

    @staticmethod
    def async_get_options_flow(config_entry: ConfigEntry) -> ExampleOptionsFlow:
        """Return the options flow."""
        return ExampleOptionsFlow()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Handle a flow started by the user."""
        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                identity = await async_probe_device(
                    user_input[CONF_HOST],
                    user_input[CONF_PASSWORD],
                    verify_ssl=user_input[CONF_VERIFY_SSL],
                )
            except DeviceError as exc:
                audit("setup", "failure")
                errors["base"] = _error_key(exc)
            else:
                await self.async_set_unique_id(identity.serial)
                self._abort_if_unique_id_configured()
                audit("setup", "success")
                return self.async_create_entry(
                    title=f"{identity.model} {identity.serial[-4:]}",
                    data={
                        CONF_HOST: validate_host(user_input[CONF_HOST]),
                        CONF_VERIFY_SSL: user_input[CONF_VERIFY_SSL],
                        CONF_PASSWORD: await async_encrypt_secret(
                            self.hass, user_input[CONF_PASSWORD]
                        ),
                    },
                )
        # The submitted secret is never echoed back into the form.
        return self.async_show_form(
            step_id="user", data_schema=USER_SCHEMA, errors=errors
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Start reauthentication."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask for a new secret and verify it against the same device."""
        errors: dict[str, str] = {}
        entry = self._get_reauth_entry()
        if user_input is not None:
            try:
                identity = await async_probe_device(
                    entry.data[CONF_HOST],
                    user_input[CONF_PASSWORD],
                    verify_ssl=entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
                )
            except DeviceError as exc:
                errors["base"] = _error_key(exc)
            else:
                await self.async_set_unique_id(identity.serial)
                self._abort_if_unique_id_mismatch()
                audit("reauthentication", "success", entry.entry_id)
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_PASSWORD: await async_encrypt_secret(
                            self.hass, user_input[CONF_PASSWORD]
                        )
                    },
                )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=REAUTH_SCHEMA, errors=errors
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the address; the secret is entered again for the new target."""
        errors: dict[str, str] = {}
        entry = self._get_reconfigure_entry()
        if user_input is not None:
            try:
                identity = await async_probe_device(
                    user_input[CONF_HOST],
                    user_input[CONF_PASSWORD],
                    verify_ssl=user_input[CONF_VERIFY_SSL],
                )
            except DeviceError as exc:
                errors["base"] = _error_key(exc)
            else:
                await self.async_set_unique_id(identity.serial)
                self._abort_if_unique_id_mismatch()
                audit("reconfiguration", "success", entry.entry_id)
                return self.async_update_reload_and_abort(
                    entry,
                    data_updates={
                        CONF_HOST: validate_host(user_input[CONF_HOST]),
                        CONF_VERIFY_SSL: user_input[CONF_VERIFY_SSL],
                        CONF_PASSWORD: await async_encrypt_secret(
                            self.hass, user_input[CONF_PASSWORD]
                        ),
                    },
                )
        suggested = {
            CONF_HOST: entry.data[CONF_HOST],
            CONF_VERIFY_SSL: entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
        }
        return self.async_show_form(
            step_id="reconfigure",
            data_schema=self.add_suggested_values_to_schema(
                RECONFIGURE_SCHEMA, suggested
            ),
            errors=errors,
        )


class ExampleOptionsFlow(OptionsFlowWithReload):
    """Handle the options of one device."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the polling interval."""
        if user_input is not None:
            audit("options", "success", self.config_entry.entry_id)
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                OPTIONS_SCHEMA, self.config_entry.options
            ),
        )
```

7. Create `tests/test_config_flow.py` with tests for the encrypted entry, each error followed by a created entry, loopback aliases, the duplicate abort, reauthentication, reconfiguration to the same and a different device, the options flow and probe errors in the reauthentication and reconfiguration steps, starting from the sample below. The fixture `mock_setup_entry` patches `async_setup_entry` with `create=True`, so the flow tests run before the setup module exists.

```python
@pytest.mark.usefixtures("mock_client")
async def test_reauth_updates_the_existing_entry(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """Reauthentication replaces the stored secret in place."""
    mock_entry.add_to_hass(hass)
    old = mock_entry.data[CONF_PASSWORD]
    result = await mock_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_PASSWORD: "new-secret"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_entry.data[CONF_PASSWORD] != old
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
```

**Verification check.** Run `pytest tests/test_config_flow.py --no-cov`.

**Expected outcome.** Every test passes, each error test ends with a created entry, loopback aliases are rejected, a duplicate aborts with `already_configured`, reauthentication ends with `reauth_successful` on the same entry, and reconfiguration to a different device aborts with `unique_id_mismatch`.

**On failure.** If a flow test ends without a final result, add the missing recovery step, because every error path must be completable.

**Procedure IU-10: implement the setup module.**

**Goal.** IU-10 runs setup, unload, migration and removal per config entry and wires the layers together (FR-01, FR-07, SR-005, SR-020).

**Preconditions.** IU-03, IU-05, IU-06, IU-07, IU-08 and IU-09 passed.

1. Create `{PACKAGE}/__init__.py` with the module below, whose `CONFIG_SCHEMA` is `cv.config_entry_only_config_schema(DOMAIN)` and whose `async_setup` registers the actions once for the integration.
2. Keep `async_setup_entry` as written, which decrypts the secret only to build the client, deletes the local reference, maps failures to the correct platform exceptions, checks that the device still has the stored identity, stores the coordinator in `runtime_data` and then forwards the entry to the platforms.
3. Keep `async_migrate_entry` as written, which refuses a future major version and applies additive minor-version changes only, so the previous release can still load the entry (RB-02).
4. Keep `async_unload_entry` as written, which returns the result of `hass.config_entries.async_unload_platforms`, and register every listener or task with `entry.async_on_unload` so nothing outlives the entry (FR-07, CI-016).
5. Keep `async_remove_entry` as written, which destroys the key only when no entry of the domain remains (PRIV-02).

```python
"""Example device integration."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.const import CONF_HOST, CONF_PASSWORD
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv

from .application.credentials import (
    async_decrypt_secret,
    async_encrypt_secret,
    async_remove_key,
    async_rotate_key,
    async_rotation_due,
)
from .application.factory import create_adapter
from .application.issues import sync_transport_issue
from .const import (
    CONF_VERIFY_SSL,
    CONFIG_ENTRY_MINOR_VERSION,
    DEFAULT_VERIFY_SSL,
    DOMAIN,
    PLATFORMS,
)
from .coordinator import ExampleConfigEntry, ExampleCoordinator
from .domain.errors import CannotConnectError, InvalidAuthError, SecretUnavailableError
from .infrastructure.cipher import is_encrypted
from .services import async_register_actions

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.typing import ConfigType

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register integration-wide actions once."""
    async_register_actions(hass)
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ExampleConfigEntry) -> bool:
    """Migrate 1.1 to 1.2: encrypt a legacy plaintext secret, add the verify flag."""
    if entry.version > 1:
        return False
    if entry.minor_version < CONFIG_ENTRY_MINOR_VERSION:
        data = dict(entry.data)
        stored = data.get(CONF_PASSWORD, "")
        if not is_encrypted(stored):
            data[CONF_PASSWORD] = await async_encrypt_secret(hass, stored)
        data.setdefault(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL)
        hass.config_entries.async_update_entry(
            entry, data=data, minor_version=CONFIG_ENTRY_MINOR_VERSION
        )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ExampleConfigEntry) -> bool:
    """Set up one device from a config entry."""
    if await async_rotation_due(hass):
        await async_rotate_key(hass)
    try:
        secret = await async_decrypt_secret(hass, entry.data[CONF_PASSWORD])
    except SecretUnavailableError as exc:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="secret_unavailable"
        ) from exc
    client = create_adapter(
        entry.data[CONF_HOST],
        secret,
        verify_ssl=entry.data.get(CONF_VERIFY_SSL, DEFAULT_VERIFY_SSL),
    )
    del secret
    try:
        identity = await client.async_get_identity()
    except InvalidAuthError as exc:
        raise ConfigEntryAuthFailed(
            translation_domain=DOMAIN, translation_key="invalid_auth"
        ) from exc
    except CannotConnectError as exc:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="cannot_connect"
        ) from exc
    if identity.serial != entry.unique_id:
        raise ConfigEntryNotReady(
            translation_domain=DOMAIN, translation_key="wrong_device"
        )
    coordinator = ExampleCoordinator(hass, entry, client)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    sync_transport_issue(hass, entry)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ExampleConfigEntry) -> bool:
    """Unload the platforms; listeners are removed with them."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_remove_entry(hass: HomeAssistant, entry: ExampleConfigEntry) -> None:
    """Destroy the encryption key when the last entry is removed."""
    if not hass.config_entries.async_entries(DOMAIN):
        await async_remove_key(hass)
```

6. Create `tests/test_init.py` with tests for setup and unload, offline and rejected-credential setup, a different device at the address, a lost key store, an overdue key rotation, key removal with the last entry, key survival while another entry remains and both migration paths, starting from the sample below.

```python
@pytest.mark.parametrize(
    ("exception", "expected"),
    [
        pytest.param(LibConnectionError, ConfigEntryState.SETUP_RETRY, id="offline"),
        pytest.param(LibAuthError, ConfigEntryState.SETUP_ERROR, id="auth"),
    ],
)
async def test_setup_failures_map_to_platform_states(
    hass: HomeAssistant,
    mock_entry: MockConfigEntry,
    mock_client: MagicMock,
    exception: type[Exception],
    expected: ConfigEntryState,
) -> None:
    """Offline retries later; bad credentials start reauthentication."""
    mock_client.get_status.side_effect = exception
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    assert mock_entry.state is expected
    if exception is LibAuthError:
        assert any(hass.config_entries.flow.async_progress_by_handler(DOMAIN))
```

**Verification check.** Run `pytest tests/test_init.py --no-cov`.

**Expected outcome.** The entry loads and unloads cleanly, offline devices leave the entry in `SETUP_RETRY`, rejected credentials leave it in `SETUP_ERROR` with a reauthentication flow, a lost key never creates a new key, and removing the last entry deletes the key store.

**On failure.** Read the first failing assertion, and if setup raises an unexpected exception type, map it in `async_setup_entry` rather than catching broadly (CI-012).

**Procedure IU-11: implement the entity base and the platforms.**

**Goal.** IU-11 turns the shared snapshot into entity states without business rules or device access (FR-03, FR-08, CI-067).

**Preconditions.** IU-06 and IU-10 passed.

1. Create `{PACKAGE}/entity.py` with the base class below, which sets `has_entity_name`, derives a stable unique identifier from the device serial and the entity key, and groups entities in one device (Home Assistant, "Naming entities", 2026, https://contributors.home-assistant.io/core/entities/naming/).

```python
"""Shared entity base."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import ExampleCoordinator


class ExampleEntity(CoordinatorEntity[ExampleCoordinator]):
    """Base entity bound to one device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: ExampleCoordinator, key: str) -> None:
        """Create the entity for one entity key."""
        super().__init__(coordinator)
        serial = coordinator.data.identity.serial
        self._attr_unique_id = f"{serial}_{key}"
        self._attr_translation_key = key
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, serial)},
            manufacturer="Example",
            model=coordinator.data.identity.model,
            sw_version=coordinator.data.identity.firmware,
        )
```

2. Create one file per entity platform, such as `{PACKAGE}/sensor.py` below, which sets `PARALLEL_UPDATES = 0` for read-only platforms and a small value for platforms that send commands, and reads each value from `self.coordinator.data` and never from the device.
3. Never override `available` using only `coordinator.data`, and combine it with `super().available` when an entity can disappear from the data, because the coordinator keeps the last data after a failed refresh (Home Assistant, "Mark entities unavailable when appropriate", 2026, https://contributors.home-assistant.io/core/quality-scale/entity-unavailable/).

```python
"""Sensor platform."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity
from homeassistant.const import UnitOfTemperature

from .entity import ExampleEntity

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

    from .coordinator import ExampleConfigEntry, ExampleCoordinator

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ExampleConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Add the sensors of one device."""
    async_add_entities([TemperatureSensor(entry.runtime_data)])


class TemperatureSensor(ExampleEntity, SensorEntity):
    """Temperature reported by the device."""

    _attr_device_class = SensorDeviceClass.TEMPERATURE
    _attr_native_unit_of_measurement = UnitOfTemperature.CELSIUS

    def __init__(self, coordinator: ExampleCoordinator) -> None:
        """Create the sensor."""
        super().__init__(coordinator, "temperature")

    @property
    def native_value(self) -> float | None:
        """Return the latest temperature."""
        return self.coordinator.data.temperature
```

4. Set `PLATFORMS` in `{PACKAGE}/const.py` to `[Platform.SENSOR]` and add each further platform to the list when its file exists.
5. Create `tests/test_sensor.py` with a test that one refresh publishes the temperature as a state and a test that a failed refresh makes the state `unavailable` and a later success restores it, starting from the sample below.

```python
@pytest.mark.usefixtures("mock_client")
async def test_setup_publishes_the_snapshot_as_state(
    hass: HomeAssistant, mock_entry: MockConfigEntry
) -> None:
    """One refresh publishes the temperature as a sensor state."""
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    await hass.async_block_till_done()
    state = hass.states.get(ENTITY_ID)
    assert state is not None
    assert state.state == "21.5"
```

**Verification check.** Run `pytest tests/test_sensor.py --no-cov`.

**Expected outcome.** The sensor state is `21.5` after one refresh, `unavailable` during a simulated outage and `21.5` again after recovery.

**On failure.** If the entity identifier differs, check the device name, the translation key and `has_entity_name`.

**Procedure IU-12: provide strings, icons, brand assets and user documentation.**

**Goal.** IU-12 provides every user-facing text through translation keys and ships the assets that the Marketplace requires (QS-01, CI-028, CI-030).

**Preconditions.** IU-07 to IU-11 passed.

1. Write `{PACKAGE}/strings.json` with the sections `config`, `options`, `exceptions`, `issues`, `entity` and `services`, using lowercase snake_case keys and no URLs or HTML in values, and add a `data_description` for every config flow field (Home Assistant, "Integration translations", 2026, https://contributors.home-assistant.io/core/integrations/translations/).
2. Copy the finished file to `{PACKAGE}/translations/en.json` with `cp {PACKAGE}/strings.json {PACKAGE}/translations/en.json`, because custom integrations ship compiled translations and `en.json` is required and complete.
3. Write out every string in full and use no `[%key:...%]` references, because nothing replaces references in custom integrations.
4. Write `{PACKAGE}/icons.json` for entities that need their own icon, keyed by the same translation keys.
5. Place a PNG named `icon.png` in `{PACKAGE}/brand/`, which HACS requires as a brand asset (HACS, "Integrations", 2026, https://www.hacs.xyz/docs/publish/integration/).
6. Write `README.md` with these sections: what the integration connects to, installation, every configuration and options field, supported and unsupported devices, how and how often data is updated, entities and actions, known limitations, troubleshooting, removal, the security and privacy statement and the support period.
7. Generate `{PACKAGE}/quality_scale.yaml` with every rule of the scale set to `todo` using the command below, then change each rule to `done` or `exempt` with a specific comment as the code satisfies it (Home Assistant, "The quality scale file", 2026, https://contributors.home-assistant.io/core/quality-scale/quality-scale-file/).

```bash
python3 - <<'PY' > custom_components/example_device/quality_scale.yaml
tiers = {
    "Bronze": "action-setup appropriate-polling brands common-modules config-flow config-flow-test-coverage dependency-transparency docs-actions docs-conditions docs-high-level-description docs-installation-instructions docs-removal-instructions docs-triggers entity-event-setup entity-unique-id has-entity-name runtime-data test-before-configure test-before-setup unique-config-entry",
    "Silver": "action-exceptions config-entry-unloading docs-configuration-parameters docs-installation-parameters entity-unavailable integration-owner log-when-unavailable parallel-updates reauthentication-flow test-coverage",
    "Gold": "devices diagnostics discovery discovery-update-info docs-data-update docs-examples docs-known-limitations docs-supported-devices docs-supported-functions docs-troubleshooting docs-use-cases dynamic-devices entity-category entity-device-class entity-disabled-by-default entity-translations exception-translations icon-translations reconfiguration-flow repair-issues stale-devices",
    "Platinum": "async-dependency inject-websession strict-typing",
}
print("rules:")
for tier, names in tiers.items():
    print(f"  # {tier}")
    for name in names.split():
        print(f"  {name}: todo")
PY
```

> Assumption: The manifest key `quality_scale` is added only after hassfest passes for the tier claimed, because this document did not verify how hassfest treats that key in a custom repository, and the question is recorded as OPEN-04.

**Verification check.** Run `cmp custom_components/example_device/strings.json custom_components/example_device/translations/en.json && python3 -c "import yaml;print(len(yaml.safe_load(open('custom_components/example_device/quality_scale.yaml'))['rules']))"`.

**Expected outcome.** `cmp` prints nothing because the two files are identical, and the command then prints `54`, which is the number of rules in the scale.

**On failure.** Correct the rule names to match the published list exactly, because hassfest rejects unknown or missing rules.

**Procedure IU-13: consolidate the test suite and the architecture checks.**

**Goal.** IU-13 proves behaviour, layer rules and security controls end to end with deterministic tests (TST-01 to TST-05, CI-019, CI-020).

**Preconditions.** IU-01 to IU-12 passed and every earlier unit has its own tests.

1. Create `tests/test_architecture.py` with the import rule check below, which parses every layer file and fails when a layer imports something above it (CI-010, SR-013).

```python
"""Enforce the inward-only dependency rule between layers."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

PACKAGE = Path(__file__).parents[1] / "custom_components" / "example_device"
PRESENTATION = {"config_flow", "entity", "sensor"}
# Layer directory -> module prefixes that layer must never import.
FORBIDDEN = {
    "domain": {"homeassistant", "example_lib", "cryptography", "aiohttp"},
    "infrastructure": {"homeassistant.components"},
    "application": {"example_lib", "homeassistant.components"},
}
FORBIDDEN_SIBLINGS = {
    "domain": {"application", "infrastructure", "coordinator", *PRESENTATION},
    "infrastructure": {"application", "coordinator", *PRESENTATION},
    "application": {*PRESENTATION},
}


def _imports(path: Path, layer: str) -> set[str]:
    """Return absolute module names and first-level sibling names imported."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0 and node.module:
                names.add(node.module)
            elif node.level == 1 and layer != "root":
                names.add(node.module or "")  # same-layer sibling
            elif node.level == 2 and node.module:
                names.add(node.module.split(".")[0])
    return names


@pytest.mark.parametrize("layer", sorted(FORBIDDEN))
def test_layer_imports_point_inward(layer: str) -> None:
    """No layer imports a module that sits above it."""
    for path in sorted((PACKAGE / layer).glob("*.py")):
        for name in _imports(path, layer):
            assert not any(
                name == bad or name.startswith(f"{bad}.") for bad in FORBIDDEN[layer]
            ), f"{path.name} imports {name}"
            assert name not in FORBIDDEN_SIBLINGS[layer], f"{path.name} imports {name}"


def test_adapter_implements_the_device_port() -> None:
    """The port lists exactly the operations the adapter implements."""
    from typing import get_protocol_members

    from custom_components.example_device.domain.ports import DevicePort
    from custom_components.example_device.infrastructure.adapter import (
        DeviceAdapter,
    )

    members = get_protocol_members(DevicePort)
    assert members == {"async_get_identity", "async_fetch"}
    assert all(callable(getattr(DeviceAdapter, name)) for name in members)
```

2. Create `tests/test_end_to_end.py` with the lifecycle test below, which adds the entry through the flow, reads the state, calls an action and unloads, using public interfaces only (TST-03).

```python
@pytest.mark.usefixtures("mock_client")
async def test_full_lifecycle(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """The whole lifecycle works through public interfaces only."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert entry.state is ConfigEntryState.LOADED
    entity_id = er.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, "EX123_temperature"
    )
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None
    assert state.state == "21.5"
    mock_client.get_status.reset_mock()
    await hass.services.async_call(DOMAIN, "refresh_now", blocking=True)
    assert mock_client.get_status.await_count >= 1
    await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
```

3. Create `tests/test_security.py` with the cross-cutting tests of Security Implementation, marked with `pytestmark = pytest.mark.security`, and add the performance and soak tests of TEST-1 with the markers `perf` and `soak` that `pyproject.toml` registers.
4. Add a fixed corpus of hostile payloads under `tests/fixtures/payloads/` and the replay test of Test Implementation (TST-04).
5. Give every parameter of a test function a concrete type annotation and name each test module after the module it tests (CI-011).

**Verification check.** Run `pytest --cov-fail-under=95`.

**Expected outcome.** All tests pass, the coverage table shows at least 95 percent over the package and at least 90 percent for `domain` and `application`, and the exit status is 0.

**On failure.** Add the missing test for the first uncovered line listed under Missing and re-run, and never lower the threshold.

**Procedure IU-14: implement the pipeline and its gates.**

**Goal.** IU-14 runs every gate on each change and blocks a merge on any failure (REL-01, SR-025, CI-045 to CI-047, CI-066).

**Preconditions.** IU-13 passed and the repository is hosted on GitHub.

1. Create the three workflows described in Build and CI/CD Implementation.
2. Enable branch protection on the default branch that requires the status checks `Lint, types and tests`, `hassfest` and `HACS validation`, requires one approving review and blocks force pushes (CI-046, CI-056).
3. Enable Dependabot for the `github-actions` and `pip` ecosystems with a weekly interval so updates arrive as separate pull requests (CI-066).
4. Enable private vulnerability reporting for the repository and publish the policy in `SECURITY.md` (SR-025).

**Verification check.** Open a pull request that contains a deliberate lint error.

**Expected outcome.** The check `Lint, types and tests` fails and the merge button stays blocked until the error is fixed.

**On failure.** Re-check the required status check names, which must equal the job names exactly.

**Procedure IU-15: implement the release and operations procedures.**

**Goal.** IU-15 publishes a verified release and puts the operating routines in place (REL-02, REL-03, OPS-01 to OPS-04, SR-021, SR-025, SR-026).

**Preconditions.** IU-14 passed and the rollback rehearsal of Migration and Rollback Procedures is recorded.

1. Follow the release procedure in Deployment and Release Procedures for every version.
2. Schedule the runbook routines RUN-07 to RUN-11 in the maintainers' calendar with the intervals stated there.
3. Record each rehearsal and each routine result in the release record of the matching version.

**Verification check.** Run `gh release list --limit 3` and `gh attestation verify {DOMAIN}.zip --repo {OWNER}/{REPO}` on the newest asset.

**Expected outcome.** The release is listed, and the attestation check prints `Verification succeeded`.

**On failure.** Do not announce the release, mark it as a pre-release and run RB-05.

### Data and Schema Implementation

The integration has no database. The system of record is the platform storage registry, which holds the config entry and one private key store, and runtime state lives only in the coordinator snapshot.

**Creation order.** Create the structures in this order: the domain models (IU-02), the key store schema (IU-03), the config entry and options schemas (IU-09) and the migration hook (IU-10).

| Structure | Location | Fields | Constraint |
| --- | --- | --- | --- |
| Config entry data | Platform config entries | host, secret ciphertext, verification flag | The host is validated, the secret starts with the cipher prefix and the flag is a boolean |
| Config entry options | Platform config entries | polling interval in seconds | An integer from 30 to 600 with default 60 |
| Config entry identity | Platform config entries | unique identifier equal to the device serial | A stable string that the user cannot change |
| Key store | Private store file `{DOMAIN}.key` in the platform storage folder | list of keys, newest first, and rotation time | Every key is a non-empty string and the list is never empty after creation |
| Coordinator snapshot | Memory only | identity and readings | A frozen dataclass replaced atomically on each refresh |

**Migration method.** The config flow declares `VERSION` and `MINOR_VERSION`, and `async_migrate_entry` upgrades older entries (Home Assistant, "Config entries", 2026, https://contributors.home-assistant.io/core/integrations/config-entries/). Raise the minor version for additive changes, because the previous release then still loads the entry, and raise the major version only for a breaking change, which makes the previous release refuse the entry and needs RB-02. Test every migration with an entry created at the old version, as `test_migration_encrypts_legacy_secret` does.

**Procedure DS-1: verify the stored data after a change.**

**Goal.** DS-1 confirms that no secret is stored in plaintext after setup, reauthentication or migration (SR-001, SR-020).

**Preconditions.** A test configuration directory contains a copy of the storage folder from a test instance, never from a production instance.

1. Copy the files `core.config_entries` and `{DOMAIN}.key` from the test instance into a scratch directory.
2. Run the check below, which loads the entry data and fails when the stored value is not tagged ciphertext.

```bash
python3 - <<'PY'
import json, pathlib
entries = json.loads(pathlib.Path("core.config_entries").read_text())["data"]["entries"]
for entry in entries:
    if entry["domain"] == "example_device":
        secret = entry["data"]["password"]
        assert secret.startswith("enc:v1:"), "plaintext secret stored"
        print("ok", entry["version"], entry["minor_version"])
PY
```

**Verification check.** Run the script in the scratch directory.

**Expected outcome.** The script prints `ok 1 2` for each entry of the domain and exits with status 0.

**On failure.** Restore the test instance from backup, fix the code path that stored the plaintext value and repeat.

**Rollback point.** The config entry is shared state, so take a platform backup before any migration is first run on an instance (RB-02).

### Interface and API Implementation

The integration exposes no HTTP interface. Its interfaces are the platform-facing config flow, the entities, the registered actions, the diagnostics download and the repair issues, plus the outbound device interface consumed through `{DEVICE-LIB}`. If an HTTP surface is added later, describe it with OpenAPI 3.1 and return RFC 9457 problem details (OpenAPI Initiative, 2021, https://spec.openapis.org/oas/v3.1.0; IETF, 2023, https://www.rfc-editor.org/rfc/rfc9457).

**Contract source of truth.** The contract is defined by four files that hassfest and the tests check together: `manifest.json`, `strings.json`, `services.yaml` and `quality_scale.yaml`.

| Interface | Shape | Versioning | Authentication | Error response |
| --- | --- | --- | --- | --- |
| Config flow `user` step | Fields host, password and verify flag | Flow `VERSION` and `MINOR_VERSION` | Platform administrator session | Form error keys `cannot_connect`, `invalid_auth`, `invalid_host`, `unknown` |
| Config flow `reauth_confirm` step | Field password | Same | Platform administrator session | Form error keys as above and abort `unique_id_mismatch` |
| Config flow `reconfigure` step | Fields host, password and verify flag | Same | Platform administrator session | Form error keys as above and abort `unique_id_mismatch` |
| Options flow `init` step | Field polling interval | Entry options version | Platform administrator session | Schema range error |
| Entities | State, attributes and availability from the snapshot | Entity unique identifier never changes | Platform entity access | `unavailable` when the refresh fails |
| Actions | One action per device command, plus `refresh_now` and `rotate_secret_key` | Action names never change within a major version | Administrator-only registration | Translated `HomeAssistantError` or `ServiceValidationError` |
| Diagnostics | Redacted JSON | Keys are additive | Platform administrator download | Not applicable |
| Repair issues | Translated title and description | Issue identifiers never change | Platform repairs panel | Not applicable |

**Procedure API-1: verify the contract.**

**Goal.** API-1 confirms that the code and the contract files agree and that every action and flow step is covered (QS-01, FR-01, FR-04).

**Preconditions.** IU-07 to IU-12 passed.

1. Run the platform validator through the workflow job `hassfest` described in Build and CI/CD Implementation.
2. Run `pytest tests/test_config_flow.py tests/test_services.py --no-cov` to exercise every flow step and action.
3. Compare the action names in `services.yaml` with the names registered in `services.py` using `grep -E "^[a-z_]+:" {PACKAGE}/services.yaml`.

**Verification check.** Read the hassfest job result and the output of step 3.

**Expected outcome.** The hassfest job passes, all tests pass and the action names printed in step 3 equal the names registered in code.

**On failure.** Fix the mismatching file, because the contract files must change in the same pull request as the code.

> Assumption: The hassfest job is the only available check of manifest and string structure for a custom repository, so it is not run locally, and the local run is recorded as unchecked in the final response.

### Configuration and Secrets Management

Configuration is collected through the UI and never through YAML or environment variables of the integration. The table lists every item.

| Item | Default | Allowed values | Environment |
| --- | --- | --- | --- |
| host | None, required | A valid host name or public or private address that passes `validate_host` | Set in the config flow of each user instance |
| password | None, required | Any non-empty string up to the device limit | Set in the config flow and stored only as ciphertext |
| verify_ssl | True | True or False | Set in the config flow, and False raises a repair issue |
| scan_interval | 60 seconds | Integer from 30 to 600 | Set in the options flow |
| Key store key list | Generated on first use | One or more Fernet keys, newest first | Private store file of each user instance |
| CI token | Provided by the runner for each job | Permissions `contents: read` by default | Hosted workflow runner only |
| Signing identity | Issued per workflow run through OpenID Connect | Short-lived certificate of the release workflow | Release workflow only |

**Secret handling rules.** Apply these rules to every secret.

- The only secret of the integration is the device password, and the CI needs no stored secret because the release workflow uses a short-lived signing identity.
- Store the password only as ciphertext in the config entry and the keys only in the private key store (SR-001, SR-020).
- Decrypt the password only inside `async_setup_entry`, and delete the local reference as soon as the client exists (SR-005, SR-006).
- Never place a secret in a log, an error message, a diagnostic output, a URL, a command line, a test or a sample (CI-061, CI-062, CI-068).
- Use only `example.invalid` hosts and obviously fake values such as `example-secret` in tests and samples (CI-068).
- Rotate the key at least every 365 days and immediately on suspected compromise, using `async_rotate_key` or the administrator action `rotate_secret_key` (SR-004).
- Never log the contents of the key store, and keep `*.key` in `.gitignore` (SEC-20).

**Procedure CFG-1: rotate the encryption key.**

**Goal.** CFG-1 replaces the encryption key and re-encrypts every stored secret without losing access (SR-004).

**Preconditions.** A platform backup exists and the integration is loaded.

1. Call the action `{DOMAIN}.rotate_secret_key` from Developer tools as an administrator.
2. Read the log for the record `audit event=key_rotation outcome=success`.
3. Reload each entry and confirm it loads.

**Verification check.** Run the `DS-1` script against a fresh copy of the storage files.

**Expected outcome.** Each entry holds a new ciphertext, the key list in the key store has exactly one key and every entry loads.

**On failure.** If an entry fails with `secret_unavailable`, restore the backup (RB-04) or re-enter the password through the reauthentication flow.

**Startup validation.** `async_setup_entry` validates the stored configuration on every start by decrypting the secret, contacting the device and comparing the identity with the stored unique identifier, and any failure raises the platform exception that matches the cause.

### Error Handling and Logging Implementation

Errors are classified once at the infrastructure boundary and translated once into platform outcomes at the application boundary (technical requirements, Error Handling).

| Class | Domain error | Platform outcome | User-visible result |
| --- | --- | --- | --- |
| Authentication | `InvalidAuthError` | `ConfigEntryAuthFailed` | Reauthentication flow starts |
| Reachability | `CannotConnectError` | `UpdateFailed` or `ConfigEntryNotReady` | Entities unavailable, setup retried |
| Malformed data | `CannotConnectError` from the mapper | `UpdateFailed` | Entities unavailable, one log entry |
| Invalid input | `InvalidHostError` | Form error `invalid_host` | Message under the field |
| Secret unavailable | `SecretUnavailableError` | `ConfigEntryAuthFailed` | Reauthentication flow starts |
| Wrong device | Identity mismatch | `ConfigEntryNotReady` | Retry with a translated message |
| Unexpected | Any other exception | Logged with context and converted to a failed refresh | Entities unavailable |

**Propagation rules.** Apply these rules everywhere.

- Catch only the exceptions you expect, keep `try` blocks small and use the broadest handler only in the last step of a config flow (CI-012).
- Translate library exceptions to domain errors in the adapter and domain errors to platform exceptions in the coordinator and setup module, and never let a library exception reach an entity.
- Chain every translated exception with `from exc` so the cause remains in the log.
- Raise errors with `translation_domain` and `translation_key` so users see translated text with no stack trace, host or credential (Gold rule exception-translations).

**Timeouts and retries.** The adapter applies a 10-second timeout per call, the coordinator doubles the interval after each failure up to 300 seconds with up to 10 percent jitter, and the first update after recovery returns to the base interval. A circuit-breaker effect results because the interval stays at the cap while failures continue, and the next scheduled refresh is the half-open probe. The integration never falls back to an unencrypted or unauthenticated channel (CI-064).

**Log fields and levels.** Use one logger per module named by `__name__`.

| Level | Use | Example event |
| --- | --- | --- |
| debug | Development detail | Refresh duration |
| info | Lifecycle and audit events | `audit event=setup outcome=success entry=...` |
| warning | Degradation | Three consecutive refresh failures |
| error | Failures that need attention | Integrity failure on update |

Every audit record carries the event name, the outcome, the source entry identifier and the platform timestamp. Pass log arguments lazily with `%s` placeholders.

**Never log.** Never log the password, the ciphertext, the keys, the host, the device serial, raw device payloads, tokens or exception text that came from the device.

**Procedure LOG-1: verify that logs stay clean.**

**Goal.** LOG-1 proves that no secret appears in captured logs (SR-008, SR-024).

**Preconditions.** IU-05 and IU-08 passed.

1. Run `pytest tests/test_services.py tests/test_security.py -k "rotation_keeps or logs_never_contain" --no-cov`.
2. Run `grep -rnE "_LOGGER\.(debug|info|warning|error)\(.*(password|secret|token|key)" custom_components` from the repository root.

**Verification check.** Read the output of both commands.

**Expected outcome.** The test passes and the grep prints no lines.

**On failure.** Remove the sensitive argument from the log call, and add a test that would have caught it.

### Integration Implementation

The integration connects to the following external systems, and each connection is outbound.

| System | Endpoint | Credential handling | Failure mode | Fallback |
| --- | --- | --- | --- | --- |
| Device or local service | `https://device.example.invalid` placeholder, taken from the validated config flow | Stored ciphertext, decrypted once per setup | Unreachable, rejected credentials, malformed payload | Entities unavailable, retry with back-off, reauthentication on rejection |
| Cloud service, when the device is cloud based | The vendor endpoint given by the library, over HTTPS with certificate verification | Same | Same plus service rate limits | Honour any retry hint and back off |
| Platform storage registry | In-process | Platform internal | Write failure surfaces at setup | Setup fails closed |
| Marketplace release channel | GitHub release asset | Release attestation | Failed verification | Previous version stays installed |

**Client setup rules.** Follow these rules for every client.

- Use the shared platform session with `async_get_clientsession(hass)` when the library takes an HTTP session, and never create an SSL context in the event loop (Home Assistant, "Blocking operations", 2026, https://contributors.home-assistant.io/core/internals/blocking-operations/).
- Pass the verification flag from the config entry and default it to True.
- Disable redirects for requests that carry credentials, so a redirect cannot move the secret to another host (T7).
- Send the credential only to the validated host of the entry (SR-015).
- Never contact a host that came from a device response, except a validated private address literal that the design explicitly needs.

**Contract tests.** Test the adapter against a stub, never against a live device (CI-020).

- Patch the library client where the adapter imports it, as the `mock_client` fixture does.
- For a library that speaks HTTP, run a local emulator built with an aiohttp test server under `tests/emulator/` that answers the documented endpoints and a set of malformed answers.
- Keep recorded device responses as JSON files under `tests/fixtures/` after removing every identifier and secret.

**Procedure INT-1: confirm the integration contract.**

**Goal.** INT-1 proves that every failure mode of the device connection maps to the planned outcome (FR-02, FR-08, SR-015).

**Preconditions.** IU-04, IU-06 and IU-10 passed.

1. Run `pytest tests/test_init.py tests/test_coordinator.py tests/test_mapper.py --no-cov`.
2. Run `pytest -k "loopback" --no-cov` to confirm hosts such as `127.1` never reach the adapter.

**Verification check.** Read the pytest summary line.

**Expected outcome.** The summary shows only passed tests, including the offline, rejected-credential, wrong-device and loopback cases.

**On failure.** Add the missing failure-mode test first, then fix the mapping.

## Security Implementation

This section turns the security requirements SR-001 to SR-026, the threats T1 to T10 and the secure coding rules CI-060 to CI-071 into identified controls. Every control has one identifier, one implementation step, one check and one requirement link. The standards behind the controls are NIST SP 800-218 version 1.1, whose practice groups for producing well-secured software, protecting software and responding to vulnerabilities shape the steps (NIST, 2022, https://csrc.nist.gov/pubs/sp/800/218/final), and OWASP ASVS 5.0.0, whose chapters V2 validation, V11 cryptography, V12 secure communication, V13 configuration and V14 data protection supply the verification wording (OWASP, 2025, https://asvs.owasp.org/).

| Control ID | Requirement | Implementation Step | Check |
| --- | --- | --- | --- |
| SEC-01 | SR-001, SR-020, T5, ASVS V13.3 secret management | Store the secret only as tagged authenticated ciphertext and the keys in a separate private store (IU-03, IU-09) | `test_user_flow_stores_encrypted_secret` passes and the DS-1 script prints `ok` |
| SEC-02 | SR-002, T7, RFC 9846, ASVS V12 | Keep `verify_ssl` default True, pass it to the library, require TLS 1.3 in the library where the device supports it, and raise the repair issue while verification is off (IU-04, IU-08) | `test_insecure_transport_issue_follows_the_setting` passes and the exception register lists every device that cannot meet the rule |
| SEC-03 | SR-003 | Connect directly to the configured device and add no relay, proxy or forwarding option (IU-04) | Review confirms no proxy setting exists and the egress check of SEC-13 passes |
| SEC-04 | SR-004, NIST SP 800-57 Part 1 Revision 5 | Generate keys with the library's secure generator, rotate yearly or on suspicion, include the key store in the platform backup and delete it with the last entry (IU-03, IU-07) | Rotation and removal tests pass |
| SEC-05 | SR-005 | Decrypt the secret in one place only, inside `async_setup_entry` (IU-10) | The grep for `async_decrypt_secret(` prints exactly one call site outside its definition |
| SEC-06 | SR-006, SR-009 | Delete the local secret reference immediately after building the client and record exception EXC-01 for the limits of memory wiping in Python (IU-10) | Review confirms `del secret` follows the client creation and EXC-01 exists |
| SEC-07 | SR-007 | Keep secrets out of diagnostics, exception text and repair placeholders (IU-08) | `test_diagnostics_redact_identifying_data` and `test_downloaded_diagnostics_never_contain_the_secret` pass |
| SEC-08 | SR-008, SR-024, CI-061 | Log with lazy arguments that exclude the never-log list (IU-05, IU-06) | `test_logs_never_contain_secrets_through_a_full_session` passes and the log grep prints nothing |
| SEC-09 | SR-010, SR-011, SR-012 | Write the integration in Python, accept only maintained dependencies, and record each native or memory-unsafe component with an owner and a compensating control in the exception register (IU-04, IU-14) | Dependency review at each upgrade lists the register entries and RUN-09 reviews them yearly |
| SEC-10 | SR-025, CI-066, T10, NIST SP 800-218 PW and PS groups | Pin every dependency exactly, review its licence and advisories before adoption, scan on every change and generate a software bill of materials per release (IU-14) | The advisory jobs pass and `dist/sbom.cdx.json` exists for the release |
| SEC-11 | SR-013, SR-016, CI-010 | Enforce inward-only imports with the architecture test and contain unexpected exceptions at module boundaries (IU-13) | `tests/test_architecture.py` passes |
| SEC-12 | SR-014 | Use only the platform `Store` helper for files and never call `open` or write paths (IU-03) | `grep -rnE '\bopen\(' custom_components --include='*.py'` prints nothing |
| SEC-13 | SR-015, T1, API7:2023 | Validate hosts with `validate_host`, send credentials only to the validated host and keep URLs out of code (IU-02, IU-04) | `grep -rnE 'https?://' custom_components --include='*.py'` prints nothing and the loopback tests pass |
| SEC-14 | SR-017, T9 | Register actions with `async_register_admin_service` and rely on the platform token check before any handler runs (IU-07) | `test_actions_are_admin_only` passes |
| SEC-15 | SR-018 | Grant each action and flow step the least privilege and use administrator-only registration for privileged actions (IU-09, IU-07) | Read-only user tests pass for every action |
| SEC-16 | SR-019, SR-022, CI-071 | Write one audit record for each setup, reauthentication, reconfiguration, option change, key rotation and authentication failure (IU-05, IU-09, IU-07) | Audit assertions in the flow and security tests pass |
| SEC-17 | SR-023 | Log only through the platform logging facility, which provides access control and retention, and create no custom log file (IU-05) | The compliance table records the platform retention setting and no file output exists in the code |
| SEC-18 | SR-021 | Review administrators, stored credentials and repository access once a year (IU-15) | RUN-08 record exists for the year |
| SEC-19 | SR-025, TST-06 | Publish `SECURITY.md` with a private reporting path and fix timelines of 7 days for critical, 30 for high and 90 for medium findings (IU-14) | The file exists and private reporting is enabled in the repository settings |
| SEC-20 | SR-026 | Exercise the incident response plan once a year and record findings (IU-15) | RUN-10 record exists for the year |
| SEC-21 | CI-060, T1, ASVS V2.2 | Validate every input with explicit schemas and allow-lists at the boundary (IU-02, IU-09, IU-07) | Schema and host tests pass |
| SEC-22 | CI-067, T3 | Format entity states from typed values and user messages from translated templates and never emit markup (IU-11, IU-12) | Review confirms no string interpolation of device text into states |
| SEC-23 | Secure defaults | Ship every option at its secure default, which is verification on and the shortest sensible interval bounds (IU-09) | The flow test asserts the default of `verify_ssl` is True |
| SEC-24 | T4, API4:2023 | Bound the interval, back off with jitter and ignore repeats inside a cooldown (IU-06, IU-07) | The coordinator failure test shows the interval growing |
| SEC-25 | T8, CI-065 | Bound sizes, check types and ranges and map only known fields, and replay a fixed hostile corpus (IU-04, IU-13) | `pytest -m security` passes |
| SEC-26 | SR-020, CI-062 | Enable repository secret scanning with push protection and run the private key grep before each release (IU-14) | The grep prints nothing and the repository setting is on |
| SEC-27 | CI-048, CWE weakness classes | Run Ruff with the `S` rule family and Pylint on every change (IU-01, IU-14) | `ruff check .` and `pylint custom_components` report no findings |
| SEC-28 | T10, SR-025, SLSA Build Level 2 | Build the release archive in the pipeline, attest its provenance and verify the attestation before promotion (IU-14, IU-15) | `gh attestation verify` prints `Verification succeeded` |

> Assumption: SSDF practice-level identifiers such as PW.7 were not opened in this research, so controls cite the practice groups only, and finer identifiers are recorded as OPEN-05.

**Control sample: confidentiality of the secret in the config entry.** The test below proves SEC-01 and PRIV-01 together by completing the flow and asserting that the stored value is ciphertext.

```python
@pytest.mark.usefixtures("mock_setup_entry", "mock_client")
async def test_user_flow_stores_encrypted_secret(hass: HomeAssistant) -> None:
    """The entry never holds the plaintext secret."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(result["flow_id"], INPUT)
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "EX123"
    assert result["data"][CONF_PASSWORD].startswith("enc:v1:")
    assert "example-secret" not in str(result["data"])
```

**Procedure SEC-CHECK: run the static security checks.**

**Goal.** SEC-CHECK runs the command-line checks of SEC-05, SEC-08, SEC-12, SEC-13 and SEC-26 together.

**Preconditions.** IU-01 to IU-13 passed.

1. Run the five commands below from the repository root.

```bash
grep -rnE '\bopen\(' custom_components --include='*.py'
grep -rnE 'https?://' custom_components --include='*.py'
grep -rn 'async_decrypt_secret(' custom_components --include='*.py' | grep -v 'def async_decrypt_secret'
grep -rnE '_LOGGER\.(debug|info|warning|error)\(.*(password|secret|token|key)' custom_components
grep -rnE 'BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY' custom_components tests
```

**Verification check.** Read the output of the five commands.

**Expected outcome.** The first, second, fourth and fifth commands print nothing, and the third prints exactly one line that points to `__init__.py`.

**On failure.** Remove the offending call or literal, because each match is a finding against the control named in the table.

**Exception register.** Keep a table named Exceptions in `SECURITY.md` with the columns Identifier, Control, Reason, Compensating control, Owner and Expiry date. Record EXC-01 for the limit of memory wiping in Python (SR-009), and record one row for any device that cannot verify certificates or negotiate TLS 1.3, with an expiry date no later than 12 months ahead (SR-002, SR-011).

## Testing and Verification

This section defines how the implementation is proven correct. Every test activity ties to a requirement and a pass criterion, and the Requirements Traceability table names the verification of each requirement.

### Test Implementation

**Test levels, tools and versions.** The levels and tools below follow the testing strategy of the technical requirements and the platform testing guidance (Home Assistant, "Writing tests", 2026, https://contributors.home-assistant.io/core/development/tests/).

| Level | Scope | Tool | Requirement |
| --- | --- | --- | --- |
| Unit | Domain rules, mapper, cipher with no platform and no device | pytest 9.0.3 | TST-01, CI-006 |
| Integration | Setup, coordinator, config flow, actions and diagnostics through the `hass` fixture and a mocked device library | pytest with pytest-homeassistant 2026.11.3 | TST-02, FR-01 to FR-08 |
| End to end | Setup from the flow, first refresh, an action, unload | Same | TST-03 |
| Security | Controls SEC-01 to SEC-28 and the hostile payload corpus | pytest marker `security` | TST-04 |
| Performance | Refresh timing, load, stress, soak and spike | pytest markers `perf` and `soak` | TST-05, PERF-02, PERF-05 |
| Static | Lint, format, types, docstrings and import direction | Ruff 0.17.6, Pylint 4.1.4, mypy 2.4.1 | CI-048 to CI-054 |

**Test data and environments.** Apply these rules to all tests.

- Use only the mocked library, a local emulator or JSON fixtures, and never a real device, a real network or production data (CI-020).
- Use `example.invalid` hosts and fake values such as `example-secret` (CI-068).
- Use the `freezer` fixture for time and never patch `datetime` yourself (Home Assistant, "Writing tests", 2026).
- Run tests locally in the environment of ENV-1 and in continuous integration on `ubuntu-latest` with Python 3.14.
- Keep deterministic seeds and no shared global state between tests (CI-020).

**Coverage targets.** The targets are numbers, and each is enforced by a command.

| Scope | Target | Command |
| --- | --- | --- |
| Whole package, line and branch | At least 95 percent | `pytest --cov-fail-under=95` |
| Domain and application layers | At least 90 percent line coverage | `coverage report --include="*/domain/*,*/application/*" --fail-under=90` |
| `config_flow.py` and `diagnostics.py` | 100 percent | `coverage report --include="*/config_flow.py,*/diagnostics.py" --fail-under=100` |

**Suite commands.** Run each suite with the command shown.

| Suite | Command | Expected result |
| --- | --- | --- |
| All tests with coverage | `pytest --cov-fail-under=95` | Exit status 0 |
| Security suite | `pytest -m security --no-cov` | All selected tests pass |
| Performance and soak suite | `pytest -m "perf or soak" --no-cov` | All selected tests pass |
| Slow-callback and blocking detection | `python -X dev -m pytest --no-cov` | All tests pass with no `blocking` warning from the integration |
| Architecture rule | `pytest tests/test_architecture.py --no-cov` | All tests pass |

**Procedure TEST-1: run the performance and soak checks.**

**Goal.** TEST-1 proves PERF-02 and PERF-05 against a simulated device.

**Preconditions.** IU-06 and IU-13 passed.

1. Add the performance test below, which simulates a device that answers in 5 milliseconds and asserts that the 95th percentile refresh duration stays below half of the interval.

```python
@pytest.mark.perf
async def test_p95_refresh_is_under_half_the_interval(
    hass: HomeAssistant, mock_entry: MockConfigEntry, mock_client: MagicMock
) -> None:
    """The 95th percentile refresh duration stays below 50 percent of the interval."""
    mock_client.get_status = AsyncMock(side_effect=_slow_status)
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    coordinator = mock_entry.runtime_data
    samples: list[float] = []
    for _ in range(100):
        await coordinator.async_refresh()
        assert coordinator.last_refresh_seconds is not None
        samples.append(coordinator.last_refresh_seconds)
    samples.sort()
    assert samples[94] < DEFAULT_SCAN_INTERVAL * 0.5
```

2. Add the soak test below, which filters allocations to those made by the package so Home Assistant's own timers and mock call histories do not hide or fake a leak.

```python
@pytest.mark.soak
async def test_memory_owned_by_the_package_stays_bounded(
    hass: HomeAssistant, mock_entry: MockConfigEntry, mock_client: MagicMock
) -> None:
    """Repeated refreshes do not grow memory allocated by the integration."""
    # A plain coroutine avoids the call history that a mock keeps for every call.
    mock_client.get_status = _plain_status
    mock_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(mock_entry.entry_id)
    coordinator = mock_entry.runtime_data
    for _ in range(100):
        await coordinator.async_refresh()
    only_package = [tracemalloc.Filter(True, "*/custom_components/*", all_frames=False)]
    tracemalloc.start(1)
    before = tracemalloc.take_snapshot().filter_traces(only_package)
    for _ in range(500):
        await coordinator.async_refresh()
    after = tracemalloc.take_snapshot().filter_traces(only_package)
    tracemalloc.stop()
    growth = sum(stat.size_diff for stat in after.compare_to(before, "filename"))
    assert growth < 100_000
```

3. Raise the sample count and the simulated latency before each release to the maximum entity count that the product supports, and record the numbers in the release record.

**Verification check.** Run `pytest -m "perf or soak" --no-cov`.

**Expected outcome.** Both tests pass and the summary shows `2 passed`.

**On failure.** Find the slowest stage of the refresh (adapter, mapper or publication) with `python -X dev -m pytest -m perf --no-cov`, fix it and re-run, and never raise the thresholds.

**Hostile payload corpus.** Store each hostile payload as a JSON file under `tests/fixtures/payloads/` and replay all of them with the test below, so the same inputs run on every change and a new finding becomes a new file.

```python
@pytest.mark.security
@pytest.mark.parametrize("path", CORPUS, ids=lambda p: p.stem)
def test_corpus_payloads_never_map(path: Path) -> None:
    """Every corpus file is rejected with one domain error."""
    with pytest.raises(CannotConnectError):
        map_snapshot(json.loads(path.read_text(encoding="utf-8")))
```

**Reproduce a failing test.** Run `pytest path/to/test_file.py::test_name -x -vv --no-cov` to run one test and stop at the first failure, add `--lf` to repeat only the tests that failed last time, and add `-p no:randomly` when a random-order plugin is installed. In continuous integration, download the log of the failed job, copy the failing node identifier from the summary and run it locally with the same command and the same dependency pins.

**Flaky test policy.** A test that fails and then passes without a code change is flaky. Quarantine nothing silently: open an issue within one working day, fix the cause within 5 working days, and delete the test if the cause is the test itself and its requirement is covered elsewhere.

**Manual and release checks.** Verify the reauthentication and reconfiguration flows by hand on a copy of a test configuration before each release by editing the stored credential in `core.config_entries` and starting Home Assistant (Home Assistant, "Reauthentication and reconfiguration", 2026, https://contributors.home-assistant.io/core/integrations/reauth-reconfigure/). Commission an independent review of authentication, storage and the device channel before first publication and then yearly, and triage its findings with the timelines of SEC-19.

### Acceptance Criteria and Definition of Done

**Acceptance criteria per unit.** Each criterion is observable and has a command or a measurement.

| Unit | Criterion | Measurement |
| --- | --- | --- |
| IU-01 | The empty package passes lint, format and type checks | `ruff check . && ruff format --check . && mypy custom_components` exits 0 |
| IU-02 | Unsafe hosts are rejected and safe hosts are accepted by the domain layer | `pytest tests/test_validation.py --no-cov` passes |
| IU-03 | A secret round-trips, tampering fails and rotation leaves one key | `pytest tests/test_credentials.py --no-cov` passes |
| IU-04 | Every hostile payload is rejected or mapped to unknown | `pytest tests/test_mapper.py --no-cov` passes |
| IU-05 | Audit records carry event, outcome and entry and never a secret | `pytest tests/test_onboarding.py --no-cov` passes |
| IU-06 | A failure lengthens the interval and a recovery restores it | `pytest tests/test_coordinator.py --no-cov` passes |
| IU-07 | Actions are administrator-only and raise translated errors | `pytest tests/test_services.py --no-cov` passes |
| IU-08 | Diagnostics contain no secret, host or identity and the repair issue follows the setting | `pytest tests/test_diagnostics.py --no-cov` passes |
| IU-09 | Every flow step and error path ends in a final result | `pytest tests/test_config_flow.py --no-cov` passes and `coverage report --include="*/config_flow.py" --fail-under=100` exits 0 |
| IU-10 | Setup, unload, migration and removal behave as specified | `pytest tests/test_init.py --no-cov` passes |
| IU-11 | Entities have stable unique identifiers and show the snapshot | `pytest tests/test_sensor.py --no-cov` passes |
| IU-12 | `strings.json` equals `translations/en.json` and `quality_scale.yaml` lists 54 rules | The IU-12 verification command prints `54` |
| IU-13 | Layer imports point inward and coverage meets the three targets | `pytest tests/test_architecture.py --no-cov` passes and the three coverage commands exit 0 |
| IU-14 | A failing gate blocks the merge | The deliberate lint error blocks a pull request |
| IU-15 | The release is attested and listed | `gh attestation verify` succeeds |

**Definition of done.** A unit is accepted only when every item below is true.

- The unit's verification check shows the expected outcome.
- All tests pass and the coverage commands exit 0.
- Ruff, Pylint and mypy report no findings.
- The security suite and the advisory scans pass, and the SEC-CHECK output is as expected.
- The change was reviewed by an approver other than the author with the review checklist of the coding instructions.
- The requirements traceability row of the unit is current.
- The README, the changelog and the strings are updated in the same change.
- No secret, host or personal data appears in code, tests, logs or samples.

## Build, Release and Deployment

This section covers delivering the built result to an environment. Every procedure is repeatable, and each procedure states the cleanup needed before a re-run.

### Build and CI/CD Implementation

**Build steps.** The integration has no compile step, so the build is the quality gate run followed by the packaging of the integration folder into one archive.

1. Install the pinned test requirements with `pip install -r requirements_test.txt`.
2. Run the quality gates of the table below in order.
3. Package `custom_components/{DOMAIN}` into `dist/{DOMAIN}.zip` with the paths relative to the integration folder.
4. Generate the software bill of materials and the build provenance attestation.

**Pipeline stages and quality gates.** A stage that fails stops the pipeline.

| Stage | Command | Gate threshold | Requirement |
| --- | --- | --- | --- |
| Lint | `ruff check .` | 0 findings | CI-048 |
| Format | `ruff format --check .` | 0 files to reformat | CI-051 |
| Types | `mypy custom_components` | 0 errors | CI-053 |
| Secondary lint | `pylint custom_components` | 0 findings | CI-049 |
| Tests | `pytest --cov-fail-under=95` | All pass and at least 95 percent | TST-01 |
| Layer coverage | `coverage report --include="*/domain/*,*/application/*" --fail-under=90` | At least 90 percent | CI-019 |
| Security suite | `pytest -m security --no-cov` | All pass | TST-04 |
| Performance suite | `pytest -m "perf or soak" --no-cov` | All pass | TST-05 |
| Advisories | `pip-audit` and `pip-audit -r runtime-requirements.txt` | 0 open advisories, or a recorded exception | SEC-10 |
| Platform validation | hassfest and the HACS action | Both pass with no ignored check | QS-01 |
| Peer review | Pull request approval | One approver other than the author | CI-056 |

**Pipeline excerpt: quality gates.** The first excerpt triggers the workflow, restricts the token to read access and installs the pinned requirements, with every action pinned to a full commit SHA and the tag in a comment (GitHub, "Secure use reference", 2026, https://docs.github.com/en/actions/reference/security/secure-use).

```yaml
name: CI

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  schedule:
    - cron: "0 5 * * 1"

permissions:
  contents: read

concurrency:
  group: ci-${{ github.ref }}
  cancel-in-progress: true

jobs:
  checks:
    name: Lint, types and tests
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: "3.14"
          cache: pip
          cache-dependency-path: requirements_test.txt
      - name: Install
        run: pip install -r requirements_test.txt
```

**Pipeline excerpt: gates.** The second excerpt runs the gates of the table in order.

```yaml
      - name: Ruff lint
        run: ruff check .
      - name: Ruff format
        run: ruff format --check .
      - name: Type check
        run: mypy custom_components
      - name: Pylint
        run: pylint custom_components
      - name: Tests with coverage
        run: pytest --cov-fail-under=95
      - name: Layer coverage
        run: coverage report --include="*/domain/*,*/application/*" --fail-under=90
      - name: Security suite
        run: pytest -m security --no-cov
      - name: Performance and soak suite
        run: pytest -m "perf or soak" --no-cov
      - name: Advisory scan of the environment
        run: pip-audit
      - name: Advisory scan of the runtime requirements
        run: |
          python3 -c "import json;print('\n'.join(json.load(open('custom_components/example_device/manifest.json'))['requirements']))" > runtime-requirements.txt
          pip-audit -r runtime-requirements.txt
```

**Pipeline excerpt: validation.** The validation workflow runs hassfest and the HACS action on every push, pull request and each night, because the platform tracks new releases and new rules (Home Assistant, "Validation checks", 2026, https://contributors.home-assistant.io/marketplace/reference/validation/).

```yaml
name: Validate

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  schedule:
    - cron: "0 5 * * *"
  workflow_dispatch:

permissions:
  contents: read

jobs:
  hassfest:
    name: hassfest
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: home-assistant/actions/hassfest@9e9565e68f5a70d874202871f4c4064d23814235 # master

  hacs:
    name: HACS validation
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: hacs/action@1ebf01c408f29afcb6406bd431bc98fd8cbb15aa # main
        with:
          category: integration
```

**Pipeline excerpt: release.** The release workflow starts only from a version tag and holds the minimum permissions that signing needs.

```yaml
name: Release

on:
  push:
    tags: ["v*"]

permissions:
  contents: read

jobs:
  release:
    name: Build, attest and publish
    runs-on: ubuntu-latest
    permissions:
      contents: write
      id-token: write
      attestations: write
      artifact-metadata: write
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          persist-credentials: false
      - uses: actions/setup-python@6d4fd22b20465ccc0f7354476588e8df7c9ca0e0 # v7.1.0
        with:
          python-version: "3.14"
      - name: Check the tag against the manifest version
        run: |
          version=$(python3 -c "import json;print(json.load(open('custom_components/example_device/manifest.json'))['version'])")
          test "v${version}" = "${GITHUB_REF_NAME}"
          echo "VERSION=${version}" >> "$GITHUB_ENV"
      - name: Build the release archive
        run: |
          mkdir dist
          cd custom_components/example_device
          zip -r -X ../../dist/example_device.zip . -x "*/__pycache__/*" "__pycache__/*"
```

```yaml
      - name: Generate the software bill of materials
        run: |
          python3 -c "import json;print('\n'.join(json.load(open('custom_components/example_device/manifest.json'))['requirements']))" > dist/runtime-requirements.txt
          python3 -m venv .sbom-venv
          .sbom-venv/bin/pip install -r dist/runtime-requirements.txt
          pip install cyclonedx-bom==9.0.0
          cyclonedx-py environment .sbom-venv/bin/python --sv 1.7 --of JSON --output-reproducible -o dist/sbom.cdx.json
      - name: Extract the release notes
        run: |
          awk -v v="$VERSION" '$0 ~ "^## \\[" v "\\]" {f=1; next} /^## \\[/ {f=0} f' CHANGELOG.md > dist/release-notes.md
          test -s dist/release-notes.md
      - name: Attest the build provenance
        uses: actions/attest@1e69f48acb82d1966a394da916b4c1698aa569d6 # v4.2.2
        with:
          subject-path: dist/example_device.zip
      - name: Publish as a pre-release
        env:
          GH_TOKEN: ${{ github.token }}
        run: gh release create "$GITHUB_REF_NAME" dist/example_device.zip dist/sbom.cdx.json --prerelease --title "$GITHUB_REF_NAME" --notes-file dist/release-notes.md
```

**Resolve the SHA of an action.** Run the command below for each action and replace the SHA in the workflow, and let Dependabot propose later updates.

```bash
git ls-remote https://github.com/actions/checkout refs/tags/v7.0.1 'refs/tags/v7.0.1^{}'
```

**Artefacts.** Each release produces three artefacts: `{DOMAIN}.zip`, `sbom.cdx.json` and the provenance attestation stored by GitHub.

**Versioning and provenance rules.** Follow these rules for every release.

- Use Semantic Versioning 2.0.0, raise the major version for a breaking change, the minor version for a compatible feature and the patch version for a compatible fix (semver.org, 2013, https://semver.org/).
- Keep the manifest `version`, the Git tag without the leading `v` and the first versioned heading of the changelog identical, and let the release workflow fail when the tag and the manifest differ.
- Write commit messages as Conventional Commits and the changelog in Keep a Changelog 1.1.0 format (conventionalcommits.org, 2018, https://www.conventionalcommits.org/en/v1.0.0/; keepachangelog.com, 2023, https://keepachangelog.com/en/1.1.0/).
- Attest every release archive with `actions/attest`, which provides SLSA build provenance at Build Level 2 by itself (GitHub, "Artifact attestations", 2026, https://docs.github.com/en/actions/concepts/security/artifact-attestations).
- Generate the software bill of materials in CycloneDX format from a clean environment that holds only the manifest requirements (OWASP, CycloneDX, 2026, https://github.com/CycloneDX/cyclonedx-python/).

**Procedure CI-1: enable and verify the pipeline.**

**Goal.** CI-1 puts the three workflows in place and proves each gate blocks a bad change (REL-01).

**Preconditions.** IU-13 passed and the repository is on GitHub.

1. Commit `ci.yml`, `validate.yml`, `release.yml` and `dependabot.yml` under `.github/`.
2. Lint the workflows with `actionlint .github/workflows/*.yml`.
3. Open a pull request and watch the jobs `Lint, types and tests`, `hassfest` and `HACS validation` run.
4. Mark those three jobs as required status checks in the branch protection settings.

**Verification check.** Run `actionlint .github/workflows/*.yml` and open the pull request.

**Expected outcome.** The linter prints nothing and exits 0, and all three jobs pass on a correct change and fail on a deliberate defect.

**On failure.** Read the first failing step in the job log and fix the workflow, and re-run only that job.

### Deployment and Release Procedures

**Environments.** The integration deploys into the user's own installation, so the environments are the stages a build passes through.

| Environment | Purpose | Reached by | Release approval role |
| --- | --- | --- | --- |
| Development container or local environment | Build, test and lint | The developer | None |
| Continuous integration | Gates on every change | Push and pull request | Independent reviewer approves the pull request |
| Disposable test instance | Release smoke checks | Manual install of the pre-release | Release manager |
| Early adopters | Seven-day canary | Marketplace pre-release | Release manager |
| General availability | All users | Promotion of the pre-release to a full release | Release manager with security reviewer sign-off on all Must requirements |

**Procedure REL-1: publish a release.**

**Goal.** REL-1 publishes one verified version to early adopters and then to everyone (REL-02, SR-025, T10).

**Preconditions.** Every gate passed on the default branch, the changelog has a section for the version, the rollback rehearsal of RB-01 is recorded for the previous version, and the security reviewer confirmed that every Must requirement has passing evidence.

1. Update `manifest.json` `version`, the `hacs.json` minimum Home Assistant version if it changed, and move the changelog entries from Unreleased to a heading `## [X.Y.Z] - YYYY-MM-DD`.
2. Open a pull request with the three changes and obtain one approval from someone other than the author.
3. Merge the pull request after all required checks pass.
4. Create and push a signed tag with `git tag -s vX.Y.Z -m "vX.Y.Z" && git push origin vX.Y.Z`.
5. Wait for the release workflow to finish and confirm that it created a pre-release with the archive and the software bill of materials.
6. Verify the provenance with `gh attestation verify {DOMAIN}.zip --repo {OWNER}/{REPO}` after downloading the archive.
7. Run the smoke checks below on a disposable test instance.
8. Leave the release marked as a pre-release for 7 days, handle every regression report with RB-01, then promote it with `gh release edit vX.Y.Z --prerelease=false --latest`.

**Smoke checks.** Run each check on the disposable test instance after installing the pre-release.

| Check | Action | Expected result |
| --- | --- | --- |
| Install | Install the pre-release from the Marketplace or HACS and restart | The integration appears in the list of integrations with the new version |
| Setup | Add the integration with a test device or emulator | The entry is created and entities show states |
| Secret storage | Run the DS-1 script on a copy of the storage files | It prints `ok` |
| Diagnostics | Download diagnostics | The file contains no host, secret or serial |
| Log | Search the log for the integration name | No error and no secret |
| Unload | Reload and then remove the entry | No error, and the key store is removed with the last entry |

**Release notes procedure.** Take the release notes from the changelog section of the version, and make sure they state each user-visible change, each security fix with a description of the fix (SR-025), the minimum Home Assistant version, the support period for the version, and the deletion behaviour on removal (PRIV-02). The release workflow copies the section into the release body, and the check `test -s dist/release-notes.md` fails the workflow when the section is empty.

**Cleanup before a re-run.** If the workflow failed after creating a tag, delete the failed pre-release with `gh release delete vX.Y.Z --cleanup-tag` and tag the fixed commit again, because published versions are never rewritten.

**Verification check.** Run `gh release view vX.Y.Z --json isPrerelease,assets`.

**Expected outcome.** The output lists `{DOMAIN}.zip` and `sbom.cdx.json`, and `isPrerelease` is `true` during the canary period and `false` after promotion.

**On failure.** Keep the release as a pre-release and run RB-05.

### Migration and Rollback Procedures

**Migration steps.** Apply these steps whenever stored data changes.

1. Change `MINOR_VERSION` for an additive change and `VERSION` only for a breaking change.
2. Extend `async_migrate_entry` and add a test that starts from an entry at the old version.
3. Take a platform backup on the test instance, then install the new version and confirm the entry loads at the new version.
4. Install the previous version over it and confirm the entry still loads, which holds for minor-version changes only.

**Rollback points.** Each row names a measurable trigger, the steps, the verification and the data loss risk. The decision owner is the release manager for RB-01, RB-02 and RB-05, and the security reviewer for RB-03 and RB-04.

| Rollback Point | Trigger | Steps | Verification |
| --- | --- | --- | --- |
| RB-01 | Two or more independent reports of failed setup or unavailable entities caused by the release within 72 hours of promotion, or one confirmed credential exposure | Mark the release as a pre-release, publish a patch release or tell users to install the previous version through the Marketplace version selector, and restart | The previous version shows in the integration list and entities return to their states within one poll interval |
| RB-02 | An entry reaches `MIGRATION_ERROR` or a migrated entry fails to load on the test instance | Restore the platform backup taken before the update, reinstall the previous version and restart | The entry loads and the DS-1 script prints `ok`, and the data loss risk is the changes made after the backup |
| RB-03 | Restore rehearsal or a real restore leaves an entry without a readable secret | Restore both the configuration and the key store from the same backup, and reload the entry | The entry loads and no reauthentication request is raised |
| RB-04 | Key rotation ends with `secret_unavailable` on any entry | Restore the backup taken before rotation, or re-enter the password through the reauthentication flow of each affected entry | Each entry loads and the key list holds one key |
| RB-05 | The release workflow fails or the attestation does not verify | Delete the pre-release with its tag, fix the cause and publish a new patch version | `gh attestation verify` succeeds on the new archive |

**Procedure RB-R: rehearse the rollback before each release.**

**Goal.** RB-R proves that RB-01 and RB-03 work and takes under 1 hour in total (REL-03, OPS-01, OPS-02).

**Preconditions.** A disposable test instance runs the previous version and a backup of its configuration exists.

1. Install the new pre-release over the previous version and confirm the entry loads.
2. Install the previous version again through the version selector and confirm the entry loads.
3. Remove the test entry, restore the backup and confirm the entry and its key return.
4. Record the start and end time and the result in the release record.

**Verification check.** Compare the recorded duration with 1 hour.

**Expected outcome.** Every step passes and the total duration is under 1 hour.

**On failure.** Block the release, fix the cause and repeat the rehearsal.

> Assumption: The recovery objectives of one backup cycle and one hour are proposed defaults carried from the technical requirements, and they need confirmation against formal product requirements (OPEN-06).

## Observability and Operations

This section describes how the running integration is monitored and supported. The integration runs inside the user's installation, so its monitoring surface is the platform itself: entity availability, repair issues, the log, diagnostics and the event log of the platform. No telemetry leaves the home and distributed tracing does not apply to a single-process integration, as the technical requirements state, so this document implements no OpenTelemetry exporter.

**Signals.** The signals below are implemented by the units shown, and each is visible without any external service.

| Signal | Source | Where it is visible | Unit |
| --- | --- | --- | --- |
| Entity availability | The coordinator through `CoordinatorEntity` | Dashboards and the entity state | IU-06, IU-11 |
| Refresh duration | `last_refresh_seconds` on the coordinator | Diagnostics download and debug log | IU-06, IU-08 |
| Consecutive failures | `consecutive_failures` on the coordinator | Diagnostics download | IU-06, IU-08 |
| Current update interval | `update_interval_seconds` | Diagnostics download | IU-08 |
| Back-off warning | One warning after three consecutive failures | Log | IU-06 |
| Authentication failure | A reauthentication flow and an audit record | Notifications panel and log | IU-06, IU-09 |
| Insecure transport | Repair issue while certificate verification is off | Repairs panel | IU-08 |
| Audit events | Audit records on the audit logger | Log | IU-05 |

**Service level indicators and objectives.** Targets are checked in the performance suite and in the diagnostics that users attach to issues, because no production telemetry exists.

| SLI | SLO | Window | Alert Rule |
| --- | --- | --- | --- |
| Share of refreshes that finish within 50 percent of the poll interval | 95 percent | Each performance test run of 100 refreshes | The performance suite fails the build when the 95th percentile exceeds the limit |
| Share of consecutive refresh failures below three | 100 percent in the test environment | Each soak test run | The soak test fails the build when a failure series reaches three |
| Time from device recovery to entity recovery | One poll interval | Each failure test | The coordinator test fails the build when recovery needs more than one interval |

**Alert rules.** The alerts are thresholds that the platform surfaces to the administrator, and each links to a runbook entry.

| Condition | Threshold | Surface | Runbook |
| --- | --- | --- | --- |
| Authentication failure | Any single failure | Reauthentication notification | RUN-01 |
| Device unreachable | Three consecutive refresh failures | Warning in the log and unavailable entities | RUN-02 |
| Key unreadable | Any occurrence | Reauthentication notification | RUN-03 |
| Slow refresh | The 95th percentile above 50 percent of the interval in diagnostics | Maintainer review of the diagnostics | RUN-04 |
| Integrity failure on update | Any occurrence | Error in the log and a refused update | RUN-05 |
| Certificate verification off | While the option is off | Repair issue | RUN-06 |

**Dashboards.** Use the platform Repairs panel, the device page and the logbook, and add no custom dashboard.

**Runbook entries.** Each entry states the first diagnostic action.

| Runbook | Trigger | First diagnostic action | Resolution |
| --- | --- | --- | --- |
| RUN-01 | Authentication failure | Open the reauthentication notification and confirm the device password changed | Enter the new password in the flow and confirm the entry reloads |
| RUN-02 | Device unreachable | Ping the device address from the host network and read the integration log line | Restore the network or the device, and the next refresh recovers the entities |
| RUN-03 | Key unreadable | Check that `.storage/{DOMAIN}.key` exists in the backup used | Restore the matching backup (RB-03) or re-enter the password |
| RUN-04 | Slow refresh | Download diagnostics and read `last_refresh_seconds` and the interval | Raise the interval within its bounds or profile the adapter and mapper |
| RUN-05 | Integrity failure on update | Run `gh attestation verify` on the downloaded archive | Keep the current version, report the failure to the maintainers and run RB-05 |
| RUN-06 | Certificate verification off | Open the repair issue and read the explanation | Turn verification on in the reconfigure flow or record an exception in the register |
| RUN-07 | Monthly dependency review | List open Dependabot pull requests and advisories | Merge one upgrade per pull request after all gates pass and record the result |
| RUN-08 | Annual access review (SR-021) | List repository administrators, deploy keys and stored secrets | Remove any access that is no longer needed and record the review |
| RUN-09 | Annual memory-safety review (SR-012) | Read the exception register entries | Reduce or re-approve each entry with an owner and record the review |
| RUN-10 | Annual incident exercise (SR-026) | Walk through detection, containment, notification and recovery for a simulated credential leak | Record findings and fix actions with owners and dates |
| RUN-11 | Annual standards re-check (OPS-04) | Compare each edition in References and Sources with the publisher page | Update this document in the same change that adopts a new edition |

**Vulnerability intake.** Reports arrive through the private reporting path of the repository and the issue tracker for non-security defects. Triage each report within 2 working days, assign a severity, fix within the timelines of SEC-19 and verify each fix with a regression test (SR-025, TST-06).

**Backup, restore and capacity.** Configuration is covered by the platform backup, a restore is rehearsed once per release cycle with RB-R, and a capacity review runs when the entity count exceeds ten times the design point (OPS-01, OPS-04).

## Compliance Implementation

The obligations below shape the implementation, and each has the implementation step that satisfies it and the evidence to produce. The standards come from the compliance section of the technical requirements and the security architecture requirements, and the regulatory rows are engineering guidance only. This content is not legal advice and needs legal review before it is relied on for any compliance decision.

| Obligation | Source | Implementation Step | Evidence |
| --- | --- | --- | --- |
| Data protection by design and by default | GDPR Article 25 | Collect only host, secret and verification flag at setup (IU-09), redact diagnostics (IU-08) and delete the key with the last entry (IU-10) | Data inventory below, flow test and removal test results |
| Security of processing | GDPR Article 32 | Encrypt at rest and in transit, apply least privilege and run the security suite (SEC-01 to SEC-28) | Security suite report and SEC-CHECK output |
| Secure by design, vulnerability handling, software bill of materials and updates | Cyber Resilience Act Annex I, Regulation (EU) 2024/2847 | Gate delivery (IU-14), publish `SECURITY.md` with timelines (SEC-19), attach a software bill of materials and an attestation to each release (REL-1) and state the support period in the release notes | Pipeline records, advisory log, `sbom.cdx.json`, attestation and release notes |
| Cryptography, access control, logging and incident management controls | ISO/IEC 27001:2022 Annex A | Implement SEC-01, SEC-04, SEC-14 to SEC-17 and SEC-20 | Control mapping in the security architecture requirements and review records |
| Control catalogue for access control, identification, audit and communication protection | NIST SP 800-53 Revision 5 | Implement the controls mapped in the security architecture requirements | Control tests per release and the traceability table |
| Secure development practices | NIST SP 800-218 version 1.1 | Pin dependencies, review changes, scan and sign releases (SEC-10, SEC-28) | Release pipeline records |
| Build provenance | SLSA specification, build track Level 2 | Attest each release archive from the hosted workflow, which GitHub states provides Build Level 2 by itself (SEC-28) | Verified attestation of each release |
| Quality tier rules for published integrations | Home Assistant integration quality scale | Maintain `quality_scale.yaml` and run hassfest (IU-12, IU-14) | Rule status file and hassfest job result |
| Marketplace and catalogue requirements | Home Assistant and HACS publishing rules | Provide manifest keys, brand asset, `hacs.json`, a full release, and passing hassfest and HACS actions (IU-01, IU-12, REL-1) | Passing validation jobs and the published release |
| Privacy management concepts for erasure and retention | ISO/IEC 27701 | Document retention and deletion in the release notes and the README (IU-12) | README privacy statement and release notes |

**Data inventory.** The inventory below classifies the data with the classes of the security architecture requirements.

| Data | Class | Stored | Protection |
| --- | --- | --- | --- |
| Device password | Restricted | Config entry as tagged ciphertext | Encrypted at rest, decrypted once per setup, never logged |
| Encryption keys | Restricted | Private key store file | Separate file, destroyed with the last entry, covered by the platform backup |
| Device address | Confidential | Config entry | Redacted from diagnostics and never logged |
| Device serial and model | Confidential | Memory snapshot and unique identifier | Redacted from diagnostics |
| Entity states | Internal | Memory snapshot and platform state machine | Integrity through atomic snapshot replacement |
| Audit records | Internal | Platform log | Platform log access control and retention, no secret values |

**Retention and erasure.** Removing an entry deletes the entry and its ciphertext, removing the last entry deletes the key store, and backups age out under the platform backup retention (PRIV-02).

## Risks, Assumptions and Open Items

Each row has an identifier, an owner and a mitigation or a resolution step. Owners are roles: the maintainer owns the code and the pipeline, the security reviewer owns the security evidence, the release manager owns publication and the product owner owns the requirements.

**Risks.**

| ID | Risk | Likelihood | Impact | Owner | Mitigation |
| --- | --- | --- | --- | --- | --- |
| RISK-01 | The chosen device library is synchronous, unmaintained or unsuitably licensed | Medium | High | Maintainer | Assess maturity, licence and advisories before first release (SEC-10), and run synchronous calls in the executor only as a documented exception |
| RISK-02 | A device cannot verify certificates or negotiate TLS 1.3 | Medium | High | Security reviewer | Record a time-boxed entry in the exception register, show the repair issue and restrict the data the connection carries (SEC-02) |
| RISK-03 | A new Home Assistant release changes an interface the integration uses | Medium | Medium | Maintainer | Run hassfest nightly, test against the beta in a non-blocking job and pin the minimum version in `hacs.json` |
| RISK-04 | The key store sits beside the ciphertext, so a full copy of the storage folder or a backup exposes both | Medium | High | Security reviewer | State the limit in `SECURITY.md`, rely on platform backup protection and keep the key in a separate file that is destroyed on removal |
| RISK-05 | The test plugin lags behind a Home Assistant release, as happened during the 2026.11 beta | Medium | Low | Maintainer | Pin the plugin to the matching release and keep the beta job non-blocking |
| RISK-06 | A compromised dependency or action enters the build | Low | High | Maintainer | Pin exact versions and full action SHAs, accept one upgrade per pull request and scan every change |
| RISK-07 | A rollback has never been rehearsed when it is needed | Medium | High | Release manager | Run RB-R before each release and record the result |
| RISK-08 | Only one maintainer is available, so independent review cannot be met | Medium | Medium | Product owner | Record a decision that changes CI-056, and add an external reviewer for security-sensitive changes |
| RISK-09 | Catalogue review takes months | High | Low | Release manager | Publish with an install link in the README until the catalogue accepts the repository |
| RISK-10 | Regulatory dates or scope change | Medium | Medium | Product owner | Obtain legal review and run RUN-11 yearly |

**Assumptions.**

| ID | Assumption | Evidence gap and closing step | Owner |
| --- | --- | --- | --- |
| ASM-01 | Assumption: the device library exposes an asynchronous interface and its version and licence are fixed at first release | No library is selected, so close it during the IU-04 preconditions | Maintainer |
| ASM-02 | Assumption: the performance and recovery figures are proposed defaults pending formal product requirements | The technical requirements say so, so close it when the product requirements are approved | Product owner |
| ASM-03 | Assumption: EU regulations apply because distribution targets EU users | Legal review has not happened, so close it with a written legal review | Product owner |
| ASM-04 | Assumption: host installations provide Python 3.14.2 or newer | Older hosts need a compatibility check, so close it by testing the minimum supported host | Maintainer |
| ASM-05 | Assumption: growth beyond ten times the initial entity count triggers a snapshot design review | No growth data exists, so close it with the first capacity review | Maintainer |
| ASM-06 | Assumption: audit events are structured log records protected by the platform log controls and are not persisted in the storage registry | The technical requirements data model shows persisted audit events, so close it with the architecture owner (OPEN-08) | Architecture owner |
| ASM-07 | Assumption: the interface `UpdateFailedUnreachable` is not available in Home Assistant 2026.11.3 although the development documentation describes it, so the coordinator raises `UpdateFailed` | The class was missing from the installed 2026.11.3 package, so close it by re-checking at each release (OPEN-07) | Maintainer |
| ASM-08 | Assumption: the regulatory dates quoted from the requirements documents are current | They were not re-opened in this research, so close it with legal review | Product owner |

**Open items.**

| ID | Open item | Resolution step | Owner |
| --- | --- | --- | --- |
| OPEN-01 | The coding instructions state pytest 9.2.0 while the test plugin pins pytest 9.0.3 | Update the coding instructions to the plugin pin and re-check at each plugin release | Maintainer |
| OPEN-02 | The data mapper is placed in the infrastructure layer here and in the application layer in the layer architecture requirements | Decide the location with the architecture owner and update one of the documents | Architecture owner |
| OPEN-03 | The protection that the storage registry gives the private key store file is not verified | Inspect the file permissions and backup handling on a test instance and record any gap as a finding against SR-001 | Security reviewer |
| OPEN-04 | The effect of the manifest key `quality_scale` on hassfest in a custom repository is not verified | Run hassfest on a branch with the key and record the result | Maintainer |
| OPEN-05 | SSDF practice-level and ASVS requirement-level identifiers beyond the sections cited were not opened | Read the published tables and add exact identifiers to the control table | Security reviewer |
| OPEN-06 | The recovery objectives need confirmation | Confirm them against the formal product requirements | Product owner |
| OPEN-07 | The availability of `UpdateFailedUnreachable` differs between documentation and release | Re-test at each Home Assistant release and adopt it when installed releases include it | Maintainer |
| OPEN-08 | Persisted versus logged audit events differ between this document and the technical requirements | Align the data model of the technical requirements with the implemented behaviour | Architecture owner |
| OPEN-09 | No product requirements document exists for this platform folder, so the PERF, TST, REL, OPS, PRIV and QS labels are assigned by this document | Approve the labels or replace them with product requirement identifiers | Product owner |
| OPEN-10 | Home Assistant 2026.12 was in beta on the research date | Run the pipeline against the 2026.12 release before supporting it | Maintainer |
| OPEN-11 | The hassfest and HACS jobs, the repository secret scanning setting, and the commands `gh` and `git tag -s` were not run in this research | Run them in the target repository and record the results in the release record | Release manager |
| OPEN-12 | The standards cited from the project requirements, such as GDPR, the Cyber Resilience Act, ISO standards, NIST SP 800-53 and SP 800-57, were not re-opened | Confirm each edition on the publisher page before relying on it | Security reviewer |

## Style and Tone Standards

These standards define the language of the instructions, and each rule is short enough for a reviewer to check.

- Write every action in the imperative mood, one operation per sentence, starting with a verb.
- Use Must for mandatory actions, Must not for prohibitions and May for optional actions, with the meaning of RFC 2119 (IETF, BCP 14, https://www.rfc-editor.org/rfc/rfc2119).
- Avoid advisory modal verbs and vague words such as might, usually or easy in procedures.
- Write in plain, direct, present tense for facts, and state every number with its unit.
- Use British English spelling, matching the requirements documents.
- Define each acronym at first use and use the same name for each layer, module, unit and control everywhere, with the layer names Presentation, Application, Domain and Infrastructure.
- Write a placeholder as an uppercase word in braces such as {DEVICE-LIB}, explain it in the text and never use a real host, secret or personal value.
- Use the example domain `example_device`, the host `device.example.invalid` and the secret `example-secret` in samples.
- Put every command and sample in a fenced block with a language tag, and show the expected output after each command that has a checkable result.
- Keep lists flat with one sentence per row, and put long procedures in numbered rows.
- Write each assumption as a quoted line beginning with Assumption, and give it an identifier in the Risks, Assumptions and Open Items section.
- Cite the source of each standard claim with the title, publisher, year and URL, and keep marketing language out of the document.

## References and Sources

The sources below were opened and read on 2026-12-01 unless the group says otherwise. Years are the publication or release year, or 2026 for living documentation read in 2026.

**Home Assistant platform documentation**

- Integration quality scale. Home Assistant, 2026. https://developers.home-assistant.io/docs/core/integration-quality-scale/
- All rules of the integration quality scale. Home Assistant, 2026. https://developers.home-assistant.io/docs/core/integration-quality-scale/rules/
- The quality scale file. Home Assistant, 2026. https://contributors.home-assistant.io/core/quality-scale/quality-scale-file/
- Fetching data. Home Assistant, 2026. https://developers.home-assistant.io/docs/integration_fetching_data/
- Config flow. Home Assistant, 2026. https://developers.home-assistant.io/docs/config_entries_config_flow_handler/
- The integration manifest. Home Assistant, 2026. https://developers.home-assistant.io/docs/creating_integration_manifest/
- Running the tests. Home Assistant, 2026. https://developers.home-assistant.io/docs/development_testing/
- Diagnostics. Home Assistant, 2026. https://developers.home-assistant.io/docs/core/integration_diagnostics/
- Validating input. Home Assistant, 2026. https://contributors.home-assistant.io/core/development/input-validation/
- Probatio is our validation engine. Home Assistant, 2026. https://contributors.home-assistant.io/blog/2026/09/30/probatio-validation-engine/
- Reauthentication and reconfiguration. Home Assistant, 2026. https://contributors.home-assistant.io/core/integrations/reauth-reconfigure/
- Config entries. Home Assistant, 2026. https://contributors.home-assistant.io/core/integrations/config-entries/
- Blocking operations. Home Assistant, 2026. https://contributors.home-assistant.io/core/internals/blocking-operations/
- Async in Home Assistant. Home Assistant, 2026. https://contributors.home-assistant.io/core/internals/asyncio/
- Naming entities. Home Assistant, 2026. https://contributors.home-assistant.io/core/entities/naming/
- Icons. Home Assistant, 2026. https://contributors.home-assistant.io/core/entities/icons/
- Integration translations. Home Assistant, 2026. https://contributors.home-assistant.io/core/integrations/translations/
- Repairs. Home Assistant, 2026. https://contributors.home-assistant.io/core/integrations/repairs/
- Writing tests. Home Assistant, 2026. https://contributors.home-assistant.io/core/development/tests/
- Build your first integration. Home Assistant, 2026. https://contributors.home-assistant.io/core/integrations/tutorial/
- Log once when unavailable, and once when back. Home Assistant, 2026. https://contributors.home-assistant.io/core/quality-scale/log-when-unavailable/
- Mark entities unavailable when appropriate. Home Assistant, 2026. https://contributors.home-assistant.io/core/quality-scale/entity-unavailable/
- Set the number of parallel updates. Home Assistant, 2026. https://contributors.home-assistant.io/core/quality-scale/parallel-updates/
- Support unloading the config entry. Home Assistant, 2026. https://contributors.home-assistant.io/core/quality-scale/config-entry-unloading/
- Home Assistant Core 2026.11.3 project metadata. Home Assistant, 2026. https://raw.githubusercontent.com/home-assistant/core/2026.11.3/pyproject.toml
- Storage helper source. Home Assistant, 2026. https://github.com/home-assistant/core/blob/dev/homeassistant/helpers/storage.py
- ADR-0010 Integration configuration. Home Assistant, 2020. https://github.com/home-assistant/architecture/blob/master/adr/0010-integration-configuration.md (cited in the layer architecture requirements and not re-opened in this research).

**Marketplace and catalogue**

- Publish a custom integration. Home Assistant, 2026. https://contributors.home-assistant.io/marketplace/guides/integrations/
- Repository structure. Home Assistant, 2026. https://contributors.home-assistant.io/marketplace/reference/repository-structure/
- Get into the catalog. Home Assistant, 2026. https://contributors.home-assistant.io/marketplace/guides/catalog/
- hacs.json. Home Assistant, 2026. https://contributors.home-assistant.io/marketplace/reference/hacs-json/
- Validation checks. Home Assistant, 2026. https://contributors.home-assistant.io/marketplace/reference/validation/
- Integrations. HACS, 2026. https://www.hacs.xyz/docs/publish/integration/
- Home Assistant actions (hassfest). Home Assistant, 2026. https://github.com/home-assistant/actions

**Tools, libraries and continuous integration**

- pytest-homeassistant 2026.11.2 package page. The Home Assistant Authors, 2026. https://pypi.org/project/pytest-homeassistant/
- pytest-homeassistant and Home Assistant 2026.11.0 missing from PyPI. Home Assistant Core issue 190470, 2026. https://github.com/home-assistant/core/issues/190470
- Hello from Home Assistant, announcement of the replacement test package. pytest-homeassistant-custom-component issue 260, 2026. https://github.com/MatthewFlamm/pytest-homeassistant-custom-component/issues/260
- Ruff 0.17.6. Astral, 2026. https://pypi.org/project/ruff/
- mypy 2.4.1. mypy community, 2026. https://pypi.org/project/mypy/
- pip-audit 2.10.1. Python Packaging Authority, 2026. https://pypi.org/project/pip-audit/
- cryptography 50.0.2. Python Cryptographic Authority, 2026. https://pypi.org/project/cryptography/
- Fernet (symmetric encryption). Python Cryptographic Authority, 2026. https://cryptography.io/en/latest/fernet/
- cyclonedx-bom 9.0.0. OWASP CycloneDX, 2026. https://pypi.org/project/cyclonedx-bom/
- CycloneDX Python SBOM generator. OWASP CycloneDX, 2026. https://github.com/CycloneDX/cyclonedx-python/
- actions/checkout. GitHub, 2026. https://github.com/actions/checkout
- actions/setup-python releases. GitHub, 2026. https://github.com/actions/setup-python/releases
- actions/attest. GitHub, 2026. https://github.com/actions/attest/
- Secure use reference. GitHub, 2026. https://docs.github.com/en/actions/reference/security/secure-use
- Artifact attestations. GitHub, 2026. https://docs.github.com/en/actions/concepts/security/artifact-attestations
- Using artifact attestations to establish provenance for builds. GitHub, 2026. https://docs.github.com/en/actions/how-tos/secure-your-work/use-artifact-attestations/use-artifact-attestations

**Standards opened in this research**

- NIST SP 800-218, Secure Software Development Framework version 1.1. NIST, 2022. https://csrc.nist.gov/pubs/sp/800/218/final
- SLSA specification version 1.2. OpenSSF, 2026. https://slsa.dev/spec/v1.2/
- OWASP Application Security Verification Standard 5.0.0. OWASP, 2025. https://asvs.owasp.org/
- RFC 9846, The Transport Layer Security (TLS) Protocol Version 1.3. IETF, 2026. https://www.rfc-editor.org/rfc/rfc9846.html

**Standards and regulations carried from the project requirements and not re-opened in this research**

- Regulation (EU) 2016/679 (General Data Protection Regulation). European Union, 2016. https://eur-lex.europa.eu/eli/reg/2016/679/oj
- Regulation (EU) 2024/2847 (Cyber Resilience Act). European Union, 2024. https://eur-lex.europa.eu/eli/reg/2024/2847/oj
- ISO/IEC 27001:2022, Information security management systems. ISO, IEC, 2022. https://www.iso.org/standard/27001
- NIST SP 800-53 Revision 5, Release 5.2.0. NIST, 2025. https://csrc.nist.gov/pubs/sp/800/53/r5/upd1/final
- NIST SP 800-57 Part 1 Revision 5, Recommendation for Key Management. NIST, 2020. https://csrc.nist.gov/pubs/sp/800/57/pt1/r5/final
- OWASP API Security Top 10 2023. OWASP, 2023. https://owasp.org/API-Security/editions/2023/en/0x11-t10/
- OpenAPI Specification 3.1.0. OpenAPI Initiative, 2021. https://spec.openapis.org/oas/v3.1.0
- RFC 9457, Problem Details for HTTP APIs. IETF, 2023. https://www.rfc-editor.org/rfc/rfc9457
- RFC 2119 and BCP 14, Requirement levels. IETF, 1997. https://www.rfc-editor.org/rfc/rfc2119
- Semantic Versioning 2.0.0. semver.org, 2013. https://semver.org/
- Conventional Commits 1.0.0. conventionalcommits.org, 2018. https://www.conventionalcommits.org/en/v1.0.0/
- Keep a Changelog 1.1.0. keepachangelog.com, 2023. https://keepachangelog.com/en/1.1.0/
- ISO/IEC 27701, Privacy information management. ISO, IEC, 2025. Confirm the edition on the publisher page before use.
