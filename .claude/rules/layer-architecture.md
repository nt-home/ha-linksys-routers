---
paths:
  - "custom_components/**/*.py"
  - "tests/test_architecture.py"
---

# Layer Architecture

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Dependency Direction

- Imports MUST point inward only: presentation imports application, application imports domain and infrastructure, and infrastructure imports domain.
- Files in `domain/` MUST import only the standard library and other files in `domain/`.
- Files in `domain/` MUST NOT import `homeassistant`, the device library, `cryptography`, `aiohttp`, or any other layer.
- Files in `infrastructure/` MUST NOT import `application/`, presentation files, or `homeassistant.components`.
- Files in `application/` MUST NOT import entity platforms, `entity.py`, `config_flow.py`, the device library, or `homeassistant.components`.
- The files `__init__.py`, `coordinator.py`, and `services.py` form the application surface and MUST NOT import presentation files.
- Presentation files, which are `config_flow.py`, `entity.py`, and the platform files, MUST NOT call infrastructure directly and MUST reach the device only through the application layer.

## Boundaries

- Only `infrastructure/` MUST touch the device library, and it MUST do so only inside the adapter behind a domain port.
- Device protocol code such as HTTP calls, packet parsing, and authentication flows MUST NOT appear in the application layer.
- Device library types MUST NOT leak into entities or the domain.
- Ports MUST be `typing.Protocol` classes declared in `domain/ports.py`, and the application layer MUST depend on those ports and not on concrete classes.
- `application/factory.py` MUST be the only place that constructs an adapter.
- The mapper MUST live in `infrastructure/mapper.py` and MUST map only known fields.

## Responsibilities

- The coordinator MUST only refresh data and publish one immutable snapshot, and use-case logic MUST live in application services.
- The published snapshot MUST be a frozen dataclass that is replaced atomically on each refresh, and no layer MUST mutate data owned by another layer.
- Entities MUST read the shared coordinator snapshot only and MUST NOT hold business rules, device access, or error policy.
- A new module, port, or abstraction MUST NOT be added without a concrete current need.

## Enforcement

- `tests/test_architecture.py` is the enforcing control, and it MUST keep passing and MUST NOT be weakened to make a change pass.

## Sources

- The direction and boundary rows come from the layer requirements, Design Principles, and from the coding instructions, Architectural Foundation and CI-010.
- The per-layer import lists come from the implementation instructions, Governing rules and IU-13.
- The security anchors are SR-013 and SR-016 in the security architecture requirements.
