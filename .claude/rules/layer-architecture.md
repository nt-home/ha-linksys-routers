---
paths:
  - "custom_components/**/*.py"
  - "tests/test_architecture.py"
---

# Layer Architecture Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to every Python file of the integration package and to the architecture test.

## Dependency Direction

- Imports MUST point inward only: presentation to application, application to domain and infrastructure, and infrastructure to domain.
- Files under domain/ MUST import only the standard library and other domain modules.
- Files under infrastructure/ MUST NOT import application modules or platform files such as entity.py and config_flow.py.
- Files under application/ and coordinator.py MUST NOT import entity.py, config_flow.py or platform files.
- Presentation files MUST NOT import infrastructure and MUST reach the device only through the application layer.

## Ports and Adapters

- Only infrastructure code MUST import the device library, and the adapter MUST be built only in application/factory.py.
- Ports MUST be typing.Protocol classes in domain/ports.py and application code MUST depend on them, not on a concrete client.
- Domain models MUST be frozen dataclasses with slots, and a published coordinator snapshot MUST NOT be mutated.
- The data mapper MUST live in infrastructure/mapper.py, following the implementation instructions where the layer document differs.

## Thin Entities and Coordinator

- Entities MUST only translate the coordinator snapshot into state and MUST NOT hold business rules, device access or error policy.
- The coordinator MUST only refresh and publish one shared snapshot, and use-case logic MUST live in application services.
- New modules, ports or abstractions SHOULD be added only for a concrete current need.

## Enforcement

- tests/test_architecture.py enforces the import rules and MUST keep passing, and this file only explains the intent.

## Sources

- layer.architecture.requirements.instructions.md
- technical.implementation.instructions.md
- coding.instructions.md
