---
paths:
  - "custom_components/*/services.py"
  - "custom_components/*/config_flow.py"
  - "custom_components/*/entity.py"
  - "custom_components/*/button.py"
---

# Authentication and Access Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to actions, the config flow and entities that change state.

## Authentication and Authorisation

- Every action from a user or an external peer MUST be authenticated before any processing occurs.
- Actions MUST be registered once in async_setup with async_register_admin_service and MUST NOT be registered in async_setup_entry.
- State-changing entities MUST call async_require_admin before acting and MUST audit a refusal.
- Configuration, reauthentication and diagnostics MUST be limited to administrators.
- Identity MUST come from platform-authenticated users and MUST NOT be inferred from network location.
- The integration MUST NOT create accounts, store platform tokens or weaken platform authentication.
- Setup secrets MUST be verified against the peer before the config entry is created.

## Least Privilege

- Each component MUST receive only the privileges and capabilities its function requires.
- File access MUST be confined to the platform Store helper and code MUST NOT call open().
- Network egress MUST be limited to the configured device and update sources with no relay, proxy or forwarding option.
- Repeated action calls MUST be coalesced with a cooldown and state-changing actions MUST be idempotent.

## Enforcement

- The SEC-CHECK grep for open( and the services tests enforce this file, and it only explains the intent.

## Sources

- security.architecture.requirements.instructions.md
- technical.implementation.instructions.md
- technical.requirements.instructions.md
