---
paths:
  - "custom_components/**/*.py"
  - "tests/**/*.py"
---

# Python Coding Style

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Language and Types

- Code MUST target Python 3.14.2 or later with the Ruff target version `py314`.
- Every function signature MUST carry full type annotations, and `mypy` MUST run in strict mode with zero errors (CI-053).
- Optional values MUST use `X | None` and MUST NOT use sentinel values (CI-054).
- Domain models MUST be `@dataclass(frozen=True, slots=True)`, and a secret field MUST use `field(repr=False)`.

## Naming

- Modules and functions MUST use snake_case, and classes MUST use PascalCase.
- Exception classes MUST use PascalCase with an `Error` suffix.
- Coroutine functions MUST carry the `async_` prefix.
- Constants MUST be UPPER_SNAKE and MUST live in `const.py`.
- Private members MUST start with a single underscore.
- Test functions MUST start with `test_` and describe the observed behaviour.

## Structure

- Each function MUST do one task, MUST stay short, and MUST use early returns instead of deep nesting (CI-002, CI-013).
- State changes MUST be explicit at the call site (CI-004).
- Named constants MUST replace magic values (CI-021).
- Commented-out code MUST NOT be committed (CI-022).
- Shared behaviour SHOULD be extracted only after its second occurrence (CI-044).
- Module-level state SHOULD be minimal, and data SHOULD be passed as arguments (CI-018).

## Documentation in Code

- Every module, class, and function MUST have a Google-style docstring (CI-028).
- Comments SHOULD be full sentences that explain why and end with a period (CI-029).

## Formatting and Linting

- Code MUST be formatted by `ruff format` and MUST NOT be formatted by hand (CI-051).
- Lines MUST be at most 88 characters with 4-space indentation and double quotes (CI-052).
- A lint finding MUST be suppressed only inline with a written reason and MUST NOT be suppressed by a blanket disable (CI-050).
- Claude MUST add a written reason to every new `noqa` comment even where the sample code in the implementation instructions omits it.

## Sources

- The naming and structure rows come from the coding instructions, Naming table and CI-001 to CI-029.
- The typing and formatting rows come from the coding instructions CI-048 to CI-054 and the implementation instructions IU-01.
- The domain model row comes from the implementation instructions IU-02.
