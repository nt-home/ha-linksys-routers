---
paths:
  - "custom_components/**/*.py"
---

# Async and Concurrency

The keywords MUST, MUST NOT, SHOULD, and MAY follow BCP 14 (RFC 2119 and RFC 8174) and carry that meaning only in uppercase.

## Event Loop

- All I/O MUST be awaited in async functions, and synchronous I/O MUST NOT run on the event loop (CI-015).
- A blocking-only library call MUST run through `hass.async_add_executor_job` in the application layer and MUST NOT be wrapped inside the adapter.
- An async library SHOULD be preferred over a blocking one.
- HTTP requests MUST use `async_get_clientsession(hass)`.
- An SSL context MUST NOT be created inside the event loop.
- Event-loop callbacks MUST finish in under 100 ms, which is a proposed default.

## Timeouts and Retries

- Every outbound call MUST have a timeout (CI-016).
- The per-call timeout MUST be 10 seconds, the setup probe MUST take at most 30 seconds in total, and the certificate read MUST take at most 5 seconds.
- Back-off after a failed refresh MUST double the interval on each failure up to 300 seconds with up to 10 percent jitter, and MUST return to the base interval on recovery.
- A write to the device MUST NOT be retried automatically, and a read MAY be retried once by the library.
- Only one request at a time MUST be in flight per device.

## Refresh and Setup

- The integration MUST run one shared poll per interval and MUST do no work when no entity listens.
- The p95 refresh duration MUST stay under 50 percent of the poll interval, which is a proposed default.
- Entity states MUST be published within one event-loop turn of snapshot completion (CI-033).
- `async_setup_entry` and `async_unload_entry` MUST complete or fail within the platform timeouts and MUST NOT block.
- Read-only platforms MUST set `PARALLEL_UPDATES = 0`, and command platforms MUST set it to 1.

## Unload

- Every listener and background task MUST be registered with `entry.async_on_unload` so that unload leaves no background work.

## Performance Work

- Performance MUST be measured before it is optimised, and the method MUST be recorded (CI-034).
- A performance or soak threshold MUST NOT be raised to make a test pass.

## Enforcement

- `python -X dev -m pytest --no-cov` and the `perf` and `soak` test markers are the enforcing controls for blocking calls and slow callbacks.

## Sources

- The loop and timeout rows come from the coding instructions CI-015, CI-016, and CI-031 to CI-034 and from the implementation instructions, Error handling and Timeouts.
- The refresh rows come from the technical requirements, Performance, and the layer requirements, Async-first.
- The performance numbers are proposed defaults in the technical requirements, assumption on performance targets.
