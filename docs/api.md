# API

The API is a FastAPI service in `services/api`. Its reference documentation is generated from the
OpenAPI schema; the generator is added with the first business endpoints in Phase 1.

## Today

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/health` | Liveness check: status `ok`, API version and the loaded core components |

When the API runs locally (`make dev-api`), the interactive OpenAPI documentation is available at
`http://127.0.0.1:8000/docs`.

## Conventions

- Every request body is validated with Pydantic at the boundary; invalid input is rejected with
  a clear error, never repaired silently.
- Units in payloads follow the domain model: cm, kg, N.
- Every computed plan is re-checked by the validator before it is returned.
