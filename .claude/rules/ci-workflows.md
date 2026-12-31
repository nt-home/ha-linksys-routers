---
paths:
  - ".github/workflows/*.yml"
  - ".github/dependabot.yml"
---

# CI Workflow Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to GitHub Actions workflow files and the Dependabot configuration.

## Workflow Files

- The workflows MUST be ci.yml, validate.yml and release.yml and actionlint MUST pass after any workflow edit.
- Workflows MUST set top-level permissions to contents read and only the release job MAY raise permissions it needs.
- Every action MUST be pinned to a full commit SHA with the tag in a comment.
- Checkout steps MUST set persist-credentials to false.
- Required status check names MUST equal the job names exactly.

## Triggers and Jobs

- CI MUST run on push and pull request to main and on a weekly schedule with concurrency cancel-in-progress.
- The validation workflow MUST run hassfest and HACS validation nightly and on manual dispatch.
- CI MUST run on Python 3.14 and a Home Assistant beta job MUST be non-blocking.
- Dependabot MUST cover github-actions and pip with a weekly schedule.

## Enforcement

- Claude MUST NOT push a workflow change unless the user asks for it, and the permission ask rule for git push in .claude/settings.json confirms each push.

## Sources

- technical.implementation.instructions.md
- AGENTS.md
