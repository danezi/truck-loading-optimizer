# Testing

Tests are the main safety net of a system whose plans people act on. `make check` runs every
gate locally exactly as CI does.

## Strategy

| Level | Tool | What it covers |
| --- | --- | --- |
| Unit | pytest, Vitest | Pure functions of domain, engine, validator; React components |
| Property-based | Hypothesis | Every hard constraint: no overlap, inside bounds, payload, support area, load-bearing, delivery order, compatibility |
| Golden scenarios | pytest | Reference loads in `tests/scenarios/` with expected metrics; a lower fill rate or a new violation fails the build |
| Architecture | import-linter | The validator never imports the engine; pure packages stay pure |
| End-to-end | Playwright | The production build of the web app in Chromium |
| Repository | pytest | Workflows pinned and least-privilege, hygiene files, plan generator, authorship checks |

## Coverage gates

- 85 % for `packages/domain`, `packages/engine` and `packages/validator`.
- 70 % for the API, the tools and the web app.

## How to run

```sh
make test       # Python and web tests with coverage
make test-py    # Python only
make test-web   # Vitest only
make e2e        # Playwright against the production build
make check      # everything CI runs
```

Run a single Python test with `uv run pytest path/to/test_file.py -k name`.

## Requirement traceability

A test that covers a requirement of the specification carries its ID:

```python
@pytest.mark.req("EM-03")
def test_stacking_load_never_exceeds_box_compression_strength() -> None: ...
```

In TypeScript: `describe("[EM-03] stacking load", ...)` (also `it` and `test`). Malformed IDs
stop the test run.

`make traceability` scans these markers and writes the [traceability matrix](traceability.md);
`make trace-check` (CI job `python`) fails when:

- a marker names a requirement ID that is not in the [requirements index](requirements.md);
- a must-have (M) requirement is **due** but has no test. A requirement is due as soon as a plan
  step that delivers it is done, and at the latest when its phase is over. At the gate of a
  phase, every must-have requirement of the phase is therefore due;
- `docs/traceability.md` is out of date: run `make traceability` and commit it with the tests.
