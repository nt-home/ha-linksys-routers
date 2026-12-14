---
paths:
  - "custom_components/**/*.py"
---

# Async and Event Loop Rules

The keywords MUST, MUST NOT, SHOULD and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Scope

- These rules apply to every Python file of the integration package.

## Blocking and Timeouts

- All I/O MUST be performed in async functions and blocking calls MUST go through hass.async_add_executor_job.
- The executor MUST be used only for genuinely blocking library calls and MUST be applied in the application layer, not in the adapter.
- Every outbound call MUST have a timeout set with asyncio.timeout of 10 s for adapter calls, 5 s for certificate reads and 30 s for the setup probe.
- Per-call timeouts MUST stay well below the poll interval.
- Code MUST NOT create an SSL context on the event loop and MUST use async_get_clientsession(hass) instead.

## Lifecycle and Performance

- Tasks MUST be cancelled and listeners unsubscribed on unload, registered with entry.async_on_unload.
- Event-loop callbacks MUST complete in under 100 ms.
- The 95th percentile refresh duration MUST stay under 50 percent of the poll interval.
- Entity states MUST be published within one event-loop turn of snapshot completion.
- The integration MUST use one shared poll per interval and MUST NOT poll per entity.
- The coordinator MUST be created with config_entry and always_update set to False.
- Performance changes SHOULD be measured first and the method recorded.

## Enforcement

- The command python -X dev -m pytest --no-cov and the perf and soak markers enforce this file, and it only explains the intent.

## Sources

- coding.instructions.md
- technical.implementation.instructions.md
- technical.requirements.instructions.md
- layer.architecture.requirements.instructions.md
