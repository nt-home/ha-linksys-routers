---
paths:
  - "custom_components/**/*.py"
  - "tests/**/*.py"
---

# Python Coding Style Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to every Python file in the integration package and in the tests.

## Language and Tooling

- Code MUST target Python 3.14 or newer, carry full type annotations and pass mypy in strict mode.
- Ruff MUST format all code with line length 88, double quotes and sorted imports, and code MUST NOT be hand-formatted.
- Ruff MUST select the rule families E, F, I, UP, B, ASYNC, S, SIM and D and MUST ignore only D203 and D213.
- A lint finding MUST be suppressed only inline with a specific rule code and a reason, never by a blanket disable.

## Structure and Naming

- Every module, class and function MUST have a Google-style docstring, with types in annotations only.
- Names MUST be snake*case for modules and functions, PascalCase for classes, UPPER_SNAKE for constants and async* prefixed for coroutines.
- Each function MUST do one task and SHOULD use early returns instead of nested conditionals.
- Magic values MUST be replaced by named constants kept in const.py.
- Commented-out code MUST NOT be committed.
- Absence MUST be expressed as the type or None and not as a sentinel value.
- Module-level state MUST be minimal and data SHOULD be passed as arguments.

## Enforcement

- Ruff, Pylint and mypy in the CI lint job enforce this file, and a merge MUST NOT happen while any of them fails.

## Sources

- technical.requirements.instructions.md
- coding.instructions.md
- technical.implementation.instructions.md
