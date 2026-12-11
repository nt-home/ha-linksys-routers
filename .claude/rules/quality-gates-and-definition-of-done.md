# Quality Gates and Definition of Done

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Gate Commands

- Claude MUST run `ruff check . && ruff format --check .` with zero findings before declaring work done.
- Claude MUST run `mypy custom_components` with zero errors before declaring work done.
- Claude MUST run `pylint custom_components` with zero findings before declaring work done.
- Claude MUST run `pytest --cov-fail-under=95` before declaring work done, and the 95 percent covers line and branch coverage of the whole package.
- Claude MUST run `coverage report --include="*/domain/*,*/application/*" --fail-under=90` before declaring work done.
- Claude MUST run `coverage report --include="*/config_flow.py,*/diagnostics.py" --fail-under=100` before declaring work done.
- Claude MUST run `pytest -m security --no-cov` and `pytest tests/test_architecture.py --no-cov` before declaring work done.
- Claude MUST run `pytest -m "perf or soak" --no-cov` and `python -X dev -m pytest --no-cov` before a release and SHOULD run them when a change touches refresh or event-loop code.
- Claude MUST run `pip-audit` before declaring work done and `pip-audit -r runtime-requirements.txt` before a release.
- Claude MUST run `actionlint .github/workflows/*.yml` when a workflow file changes.
- The first failing gate MUST stop the sequence, and the cause MUST be fixed before the next gate runs.

## Static Security Checks

- Claude MUST run the six static checks of the implementation instructions, section SEC-CHECK, from the repository root before a release and after a change to credentials, logging, or networking.
- Those checks MUST find no `open(`, no URL literal, no `async_decrypt_connection(` outside the allowed modules, no secret word in a `_LOGGER` call, and no private key block.
- `CERT_NONE` MUST appear exactly once, in `infrastructure/tls.py`.

## No Weakening of Controls

- Claude MUST NOT lower a threshold, remove a rule from the Ruff selection, add a blanket suppression, skip a test, or weaken `tests/test_architecture.py` to make a gate pass.
- Claude MUST NOT disable or bypass a pre-commit hook, a required check, or a scanner.
- A command that cannot run MUST be diagnosed and fixed or reported, and it MUST NOT be assumed to pass.
- When a command differs in `pyproject.toml` or the CI workflow, the project file MUST win and this file MUST be updated in the same change.

## Definition of Done

- Work MUST NOT be reported as complete without evidence that the gates pass, no regression was found, and no secret, host, port, fingerprint, or personal data was added.
- A change MUST include its README, changelog, strings, and affected `docs/` updates in the same change (CI-030).
- Hassfest and HACS validation MUST pass in CI before a change is called complete.

## Enforcement

- The pre-commit hook, the three required CI checks, and branch protection on the default branch are the enforcing controls, and this file only explains their intent.

## Sources

- The gate commands come from the implementation instructions, Build and CI, Coverage, and Suite commands, and from `CLAUDE.md`, section Quality gates.
- The 100 percent coverage row and the performance gates come from the implementation instructions, Coverage and TEST-1.
- The static checks come from the implementation instructions, SEC-CHECK.
