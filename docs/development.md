# Development

```sh
uv sync
uv run pytest
```

Tests are offline. [respx](https://lundberg.github.io/respx/) replaces the facility APIs with responses
stored in `tests/fixtures/`, and the clock is fixed to just after the recording (`tests/conftest.py`,
`NOW`).

## Layout

| Path | Contents |
|---|---|
| `src/nersc_status_mcp/config.py` | Environment variables → `Config` |
| `src/nersc_status_mcp/client.py` | `GetClient`: GET-only, path allowlist, TTL cache with stale fallback, 5 MB cap |
| `src/nersc_status_mcp/facilities.py` | One adapter per API (`Nersc`, `Olcf`, `Iri`) → normalized systems and outages |
| `src/nersc_status_mcp/server.py` | MCP tools, server instructions, output shaping |
| `src/nersc_status_mcp/__main__.py` | CLI: stdio or Streamable HTTP |
| `tests/fixtures/nersc`, `olcf` | Responses recorded 2026-12-08 |
| `tests/fixtures/iri` | ESnet IRI reference examples (see `SOURCE.md` there) |

## Re-recording fixtures

```sh
N=https://api.nersc.gov/api/v1.2
for p in status status/outages status/outages/planned status/perlmutter status/notes; do
  curl -sf "$N/$p" -o "tests/fixtures/nersc/$(echo "$p" | tr / _).json"
done
O=https://s3m.olcf.ornl.gov/olcf/v1alpha
for p in status status/frontier status/downtimes status/downtimes/upcoming; do
  curl -sf "$O/$p" -o "tests/fixtures/olcf/$(echo "$p" | tr / _).json"
done
```

Then set `NOW` in `tests/conftest.py` to just after the recording and update the assertions that
depend on live data (which outages are open, what is scheduled next).

## Adding a facility

1. Subclass `Facility` in `facilities.py`. Set `key`, `label`, `docs`, `history`,
   `upcoming_horizon_days`, `caveats`, and a `raw_paths` regex. Implement `systems()` and `outages()`
   to return the dicts described in [data-model.md](data-model.md), passing outages through
   `checked()`.
2. Register it in `config.BUILTIN` and `server.build_facilities`.
3. Record fixtures and add tests: status mapping, outage states, and an unreachable-facility case.

If the facility implements the DOE IRI Facility API, no code is needed: set
`NERSC_STATUS_IRI=name=https://host/api/v1`.

## Design guidelines

These follow Anthropic's [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents)
and the [MCP specification](https://modelcontextprotocol.io/specification):

- Tools match questions people ask, not API endpoints.
- Output is small and predictable: normalized fields, concise/detailed, paging with a narrowing hint.
- Errors tell the model what to do next.
- Read-only is enforced in the HTTP client, not by annotations alone.
- Facility free text is data, never instructions.
