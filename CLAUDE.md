# CLAUDE.md — Home Assistant custom integrations (Python)

Shared agent instructions for every Home Assistant custom integration that follows this platform template (`custom_components/<project_name>/`, published via HACS / the Home Assistant Marketplace). Copy this file to the repository root next to `docs/`; all paths below are relative to that root. `AGENTS.md`-based tools: create `AGENTS.md` containing `@CLAUDE.md`, or the reverse, so there is one source of truth.

## Source of truth

The documents in `docs/` define the product. Follow them strictly. Read the relevant one before changing code; do not load all of them (they are large) and do not paraphrase from memory.

| Need                                                                 | Read                                                                   |
| -------------------------------------------------------------------- | ---------------------------------------------------------------------- |
| Rules (CI-xxx), naming, style, review, secure coding                 | `docs/instructions/coding.instructions.md`                             |
| Repo layout, build order, tests, CI gates, release (REL-1), rollback | `docs/instructions/technical.implementation.instructions.md`           |
| Layers, dependency rule, data flow, coordinator                      | `docs/requirements/layer.architecture.requirements.instructions.md`    |
| Security requirements SR-001..SR-026, trust boundaries               | `docs/requirements/security.architecture.requirements.instructions.md` |
| Stack, modules, APIs, performance, compliance                        | `docs/requirements/technical.requirements.instructions.md`          |
| Product scope (when present)                                         | `docs/requirements/product.requirements.instructions.md`               |

Precedence: security requirements win on security matters; otherwise the more specific document wins. If a document is silent or contradictory, stop, state the gap, and ask; never invent a requirement. Record deviations as a decision and update the document in the same change. Also read `docs/discovery/` if present.

## Non-negotiable working rules

1. **Priorities, in order of use:** consistency, reusability, maintainability, readability, scalability, extensibility. Reuse existing modules, constants and test fixtures before adding new ones. Match surrounding conventions exactly. Keep the structure lightweight (CI-005): no speculative layers, abstractions or modules.
2. **Research first** (see Research and tooling). Before any other action, gather current information from official and reputable sources using web research tools (Home Assistant developer docs at developers.home-assistant.io / contributors.home-assistant.io, HACS docs, Python docs, the device library's docs). Home Assistant changes monthly; do not rely on memory for APIs, quality-scale rules or manifest keys.
3. **Use MCP servers.** Always use `context7` for library/framework documentation and best practices (resolve the library ID, then query docs), `codebase-memory-mcp` for structure and impact analysis (index the repo if no project is indexed; check index coverage and fall back to Read/grep for gaps), and any other connected MCP server that adds context (for example `home-assistant` for live entities, logs and config entries when a test instance is connected).
4. **Use every relevant skill and tool.** Check the available skills and tools before starting and use all that apply, instead of doing by hand what a skill automates.
5. **Ask only when blocked** by a decision that is truly the user's. Otherwise pick the documented default and say so.
6. Explain what you will change in one or two lines, then do it; report outcomes faithfully, including failing checks.

## Step 0 — analyse the codebase before any change

The existing codebase is the primary source of truth. Before writing code or proposing an implementation, analyse it systematically; investigate in the repository instead of guessing.

1. Understand architecture, structure, modules, data flow, dependencies, configuration, state management, shared utilities, patterns, naming, error handling, tests and build/CI. Trace relevant features end to end; do not infer from file or directory names.
2. Read the related tests and docs to learn intended behaviour, not only current behaviour.
3. Find what to reuse or extend (functions, types, constants, fixtures, mechanisms), overlapping functionality, extension points, hidden coupling, side effects, compatibility limits, and where new code would cause duplication, conflict, inconsistent behaviour, redundant abstraction or architectural drift.
4. Do not add files, abstractions, utilities, dependencies or patterns when an existing one can be reused or extended. Keep changes minimal and match existing style exactly.
5. Before implementing, state: the relevant architecture and mechanisms, the files to reuse or modify, the conflict and duplication risks found, and the approach that best fits the codebase. Only then proceed.

## Research and tooling

Before any decision or implementation, use all relevant MCP servers and tools, especially `context7` and `codebase-memory-mcp`, and do online research, preferring official, current sources (official and vendor docs, industry standards, reputable professional resources). Verify important facts through those sources before applying them; do not rely on prior knowledge alone.

## Parallel work with sub-agents

For a sufficiently complex task, split it into independent or loosely coupled subtasks and run specialised sub-agents in parallel instead of working sequentially.

- Give each sub-agent a clear objective, scope, role, inputs, output format and constraints. Keep its context to only what it needs.
- Use sub-agents for research, analysis, implementation, verification, alternative approaches and fact-checking, and for token-heavy or repetitive work. If the task exceeds one context window, partition it, process the parts separately and synthesise incrementally.
- Keep only concise summaries, decisions and essential evidence in the main context.
- Afterwards compare and reconcile outputs, resolve contradictions, verify key claims, and produce one coherent result. Spawn targeted follow-up agents for gaps rather than redoing everything.
- Never let parallelism break dependencies, consistency or correctness. Do not run two writers on the same files.

## Architecture (see layer requirements for detail)

Lightweight layered architecture, imports point **inward only**:

```text
presentation (config_flow.py, entity.py, <platform>.py) -> application (__init__.py, coordinator.py, services.py, application/)
application -> domain (domain/) and infrastructure (infrastructure/)
infrastructure -> domain ; only infrastructure touches the device library
```

- `domain/`: stdlib only. Models, errors, ports (Protocols), validation. Never imports `homeassistant`, the device library or another layer.
- `infrastructure/`: adapter, mapper, cipher, TLS; implements domain ports; never imports application or platform files.
- `application/` and the coordinator: orchestrate setup, refresh, use cases; no device protocol code; never import entities or `config_flow.py`.
- Entities are thin: read the shared coordinator snapshot and translate it to state; no business rules, no device access, no error policy.
- Coordinator only refreshes and publishes one immutable snapshot; use-case logic lives in application services.
- Everything runs on one event loop: await async I/O, put blocking calls in `hass.async_add_executor_job`, set a timeout on every outbound call, cancel tasks and unsubscribe listeners on unload.
- `tests/test_architecture.py` enforces the import rules. Keep it passing; never weaken it.

Layout for each repository: `custom_components/<domain>/` (all runtime files, one integration per repo), `tests/` mirroring the source, `docs/`, `hacs.json`, `pyproject.toml`, `requirements_test.txt`, `README.md`, `CHANGELOG.md`, `SECURITY.md`, `LICENSE`. Full tree: implementation instructions, "Repository and Module Structure".

## Coding standards (summary of `coding.instructions.md`)

- Python 3.14+, full type annotations, `mypy` strict. Google-style docstrings on every module, class and function. Names: snake_case, PascalCase classes, UPPER_SNAKE constants in `const.py`, `async_` prefix for coroutines.
- One task per function; early returns; no commented-out code; no magic values; no duplication (CI-001..CI-022).
- Catch only expected exceptions with small `try` blocks; the bare final handler belongs only in the last config-flow step (CI-012). Fail closed on auth/integrity errors.
- Suppress a lint finding only inline and with a reason (CI-050). Never blanket-disable.
- User-facing text goes through `strings.json` / `translations/en.json`; errors are translated, never raw.
- Every change needs at least one deterministic test (no real network, clock or shared state). Domain and application layers at or above 90% line coverage.
- Conventional Commits: `type(scope): imperative subject`. One fix, feature or refactor per pull request.

## Security (see `security.architecture.requirements.instructions.md`)

- Validate every input at the boundary with allow-lists (CI-060); treat device payloads as hostile: bound size, no dynamic code, map only known fields (CI-065).
- Never log or expose secrets, tokens, keys, hosts or serials in logs, exceptions, diagnostics or entity states (CI-061). Credentials only in the platform's protected storage, encrypted (CI-062, SR-020). No custom cryptography (CI-063).
- Pin dependencies exactly; run `pip-audit`; produce an SBOM per release (CI-066). Use placeholders such as `example.invalid` in tests (CI-068).
- Touching credentials, crypto, validation, logging or dependencies triggers a security-focused review (CI-058).

## Quality gates — run before declaring work done

```bash
ruff check . && ruff format --check .
mypy custom_components
pylint custom_components
pytest --cov-fail-under=95
coverage report --include="*/domain/*,*/application/*" --fail-under=90
coverage report --include="*/config_flow.py,*/diagnostics.py" --fail-under=100
pytest -m security --no-cov
pytest tests/test_architecture.py --no-cov
pip-audit
```

Before a release, and when a change touches refresh or event-loop code, also run:

```bash
pytest -m "perf or soak" --no-cov
python -X dev -m pytest --no-cov
pip-audit -r runtime-requirements.txt
actionlint .github/workflows/*.yml   # when a workflow file changed
```

Run the six static checks in "SEC-CHECK" of the implementation instructions before a release and after a change to credentials, logging or networking. The first failing gate stops the sequence.

All must pass with zero findings. hassfest and the HACS validation run in CI; keep `manifest.json`, `quality_scale.yaml` (every rule `done` or `exempt` with a reason) and `hacs.json` valid. If a command differs in the project's `pyproject.toml` or CI workflow, the project file wins and this list is updated.

## Verification and definition of done

After every change, modification or deployment, test the whole codebase, not just the modified part, and verify real results rather than "it compiles" or "basic tests pass".

- Run the full gates above plus every relevant scenario: unit, integration, end-to-end and regression tests; edge, error, failure and validation cases; permission, authentication and authorisation cases; compatibility cases; and realistic scenarios the change could affect. Walk the affected workflow from start to finish.
- Actively look for side effects, errors, warnings, bugs, security vulnerabilities, conflicts, inconsistencies, incompatibilities, regressions, performance problems, race conditions and resource leaks, including in code that was not modified but depends on it. Do not skip tests because they seem unrelated.
- If a test, command or check cannot run, find the cause and fix it, or report it clearly. Never ignore it or assume it passes.
- Then verify GitHub Actions: review every workflow the change could affect (`ci.yml`, `validate.yml`, `release.yml`, and any other) and confirm lint, type check, tests, hassfest/HACS validation and packaging pass without new errors or warnings. Use `gh run list` / `gh run view` once the change is pushed; do not push without the user's approval.
- The work is complete only with evidence that requirements are met, tests pass, no regressions, side effects or security issues were found, and CI is healthy. Do not declare success without that evidence.
- The final report states the tests and validations performed, the result of each test group, the workflows checked, and every issue or warning found and how it was handled.

## Documentation upkeep

Update `README.md`, `CHANGELOG.md` (Keep a Changelog, Semantic Versioning), the quality scale file and any affected `docs/` document in the same change that invalidates them (CI-030).

## Final step — mandatory, always last

After all implementation and quality gates pass, execute this as the final step of every task, in this order, using the skills (do not hand-write what the skills produce):

```text
Increase the manifest version at custom_components/<project_name>/manifest.json and update the README.md to reflect these changes. Complete these updates by utilizing and executing the skills listed below:
- /project-documentation:generate-readme "." “file”
- /project-documentation:generate-changelog "." “file” "append"
- /project-documentation:commit-changes "." "all_changes"
```

Notes: bump the `version` per SemVer according to the change (patch for fixes, minor for features, major for breaking changes) before running the skills; `<project_name>` is the integration domain folder under `custom_components/`. The skill commit step creates a local commit only after its own confirmation prompt; never push, tag or release (REL-1 in the implementation instructions) unless the user asks.

## Project-specific (ha_linksys_routers)

- CI runs ruff, mypy, pylint, `pytest --cov-fail-under=95 --cov-branch`, the 90% layer-coverage gate and `pip-audit -r requirements_test.txt`.
- The `security` marker is applied module-wide (`pytestmark`) in `test_security.py`, `test_security_parity.py`, `test_hardening.py` and `test_pinning.py`; CI runs `pytest -m security --no-cov`. Mark new security tests the same way.
- Manifest and `pyproject.toml` versions must stay in step.
