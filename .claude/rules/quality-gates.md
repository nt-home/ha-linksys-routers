# Quality Gate Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules add detail to the gate commands listed in the project AGENTS.md and never replace them.

## Gate Execution

- The test commands in AGENTS.md MUST all pass with zero findings before work is declared done, and the first failing gate MUST stop the sequence.
- When pyproject.toml or a CI workflow differs from a documented command, the project file MUST win and the documents MUST be updated.
- The command pytest -m "perf or soak" --no-cov MUST be run before a release and after a change to refresh or event-loop code.
- The six SEC-CHECK greps MUST be run before a release and after a change to credentials, logging or networking.
- Ruff MUST include the S rule family and Pylint MUST run on every change.

## Review and Merge

- Each pull request MUST contain exactly one fix, one feature or one refactor.
- A change touching credentials, cryptography, validation, logging or dependencies MUST receive a security-focused review.
- A merge MUST NOT happen while a required gate fails.
- The maintainer MUST review the complete diff against the review checklist of the coding instructions before a merge.
- Branch protection MUST keep the required checks and block force pushes, and MUST require one non-author approving review only when the project has more than one maintainer (Decision D-20).

## Enforcement

- Branch protection and the required status checks enforce merging, and the pre-commit hook of ruff check and ruff format enforces local checks.

## Sources

- AGENTS.md
- technical.implementation.instructions.md
- coding.instructions.md
