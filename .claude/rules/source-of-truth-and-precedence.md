# Source of Truth and Precedence

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to every change made to this Home Assistant custom integration, which is written in Python and documented under `docs/`.

## Documents

- Claude MUST read the relevant section of the matching document under `docs/` before changing code and MUST NOT paraphrase requirements from memory.
- Claude MUST treat `docs/requirements/security.architecture.requirements.instructions.md` as winning on every security matter.
- Claude MUST let the more specific document win on every other matter, and the implementation instructions are more specific than the layer requirements.
- Claude MUST stop, state the gap, and ask the user when a document is silent or two documents contradict each other.
- Claude MUST NOT invent a requirement, an algorithm, a retention period, or a deadline that the documents do not state.
- Claude MUST record a deviation as a decision and update the affected document in the same change.
- Claude MUST present values that the documents label as proposed defaults as defaults and MUST NOT present them as fixed requirements.

## Resolved Conflicts Between Documents

- The mapper MUST live in `infrastructure/mapper.py`, because the implementation instructions and `CLAUDE.md` place it there and only the layer requirements say application.
- Presentation files MUST import only the application layer, following the layer requirements, even though the module graph in the technical requirements draws a direct presentation-to-domain edge.
- The pytest pin MUST follow the implementation instructions (OPEN-01) rather than the version in the coding instructions.
- Coverage thresholds MUST follow the implementation instructions, which are stricter than the single 90 percent figure in the coding instructions.

## Enforcement

- These rules are guidance, and the enforcing controls are the required CI checks and the architecture test named in `quality-gates-and-definition-of-done.md`.

## Sources

- Precedence comes from `CLAUDE.md`, section Source of truth, and from the implementation instructions, section Overview.
- The resolved conflicts come from the implementation instructions, repository structure notes and OPEN-01 and OPEN-02.
