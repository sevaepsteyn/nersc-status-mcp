# hpc-status-mcp

An [MCP](https://modelcontextprotocol.io) server that lets AI assistants (Claude Desktop, Claude Code,
any MCP client) answer "is Perlmutter up?", "when is the next Frontier maintenance?" or "how often was
the NERSC archive down this quarter?" from the **public** status APIs of HPC facilities. You don't
need an account, and the server holds no credentials.

| Facility | API | Public endpoints used |
|---|---|---|
| NERSC | [Superfacility API](https://docs.nersc.gov/services/sfapi/) v1.2 | `/status`, `/status/outages` (plus `/status/notes` and `/meta/*` via `hpc_api_get`) |
| OLCF | [S3M Status API](https://docs.olcf.ornl.gov/services_and_applications/s3m/api/status.html) v1alpha | `/status`, `/status/downtimes`, `/status/downtimes/upcoming` |
| Sites speaking the [DOE IRI Facility API](https://github.com/doe-iri/iri-facility-api-python) | IRI v1 | `/status/resources`, `/status/incidents`. **Experimental:** no public deployment yet; built against the reference examples |

- **One vocabulary.** Every facility maps to IRI-style terms. System status is `up|degraded|down|unknown`,
  and outage state is `planned|active|completed|cancelled`. Times are UTC. `facility_status` keeps the
  facility's own word.
- **Read-only, allowlisted.** The HTTP client only sends GET, and only to status/meta paths under the
  configured base URLs. The server cannot be used as a general proxy.
- **Polite.** Responses are cached (60 s by default). Concurrent requests share one upstream fetch.
  When a facility is unreachable, cached data is served and marked stale.
- **Honest about the data.** Known upstream quirks are flagged instead of being hidden (see below).

## Tools

| Tool | Purpose |
|---|---|
| `hpc_status_overview` | Per facility: systems by status, systems not up, outages now, next maintenance. Call first |
| `hpc_system_get` | One system: status, notes, outages now, scheduled maintenance, recent outages, 90-day summary |
| `hpc_outages_search` | Outages by facility, system, `when` (now / upcoming / past / any), time window, text; paged |
| `hpc_systems_list` | Systems and services filtered by facility, status, type, name; paged |
| `hpc_facilities_list` | What each facility publishes (history, horizon) and its caveats. No upstream calls |
| `hpc_api_get` | Raw GET of an allowlisted status path, truncated, for fields the others leave out |

All tools are annotated `readOnlyHint`. Lists take `limit`/`offset` and return `next_offset` plus a hint
on how to narrow. Most tools take `response_format=concise|detailed`.

Example: `hpc_system_get facility=nersc name=perlmutter` on 2026-12-08, trimmed:

```json
{"system": {"name": "perlmutter", "status": "up", "facility_status": "active",
            "note": "Reported up ('active'), but an outage record is active (see outages_now); ..."},
 "outages_now": [{"title": "Perlmutter - Degraded", "start": "2026-12-08T21:55:00Z", "end": null,
                  "state": "active", "impact": "degraded", "when": "started 30m ago, no end time"}],
 "scheduled": [{"title": "Perlmutter Monthly Maintenance", "start": "2026-12-16T14:00:00Z",
                "end": "2026-12-17T06:00:00Z", "when": "starts in 7d 15h, lasts 16h 0m"}],
 "last_90_days": {"outages": 10, "hours_in_outage": 71.0}}
```

`hours_in_outage` counts time under any outage record, including degraded periods and maintenance. It
is not the same as hard downtime.

## Quick start (local, stdio)

```sh
uvx --from git+https://github.com/<owner>/hpc-status-mcp hpc-status-mcp
# Claude Code:
claude mcp add hpc-status -- uvx --from git+https://github.com/<owner>/hpc-status-mcp hpc-status-mcp
```

Claude Desktop (`claude_desktop_config.json`):

```json
{"mcpServers": {"hpc-status": {"command": "uvx",
  "args": ["--from", "git+https://github.com/<owner>/hpc-status-mcp", "hpc-status-mcp"]}}}
```

## Running as a shared HTTP service

```sh
hpc-status-mcp --http --host 0.0.0.0 --port 8000      # Streamable HTTP at /mcp, health at /healthz
```

[deploy/k8s/hpc-status-mcp.yaml](deploy/k8s/hpc-status-mcp.yaml) runs it non-root with a read-only root
filesystem, no service-account token and no Secrets. It needs outbound HTTPS only.

| Variable | Meaning |
|---|---|
| `HPC_STATUS_FACILITIES` | Built-ins to enable: `nersc,olcf` (default) |
| `HPC_STATUS_IRI` | IRI-compatible facilities, e.g. `alcf=https://host/api/v1,esnet=https://...` |
| `HPC_STATUS_NERSC_URL`, `HPC_STATUS_OLCF_URL` | Override base URLs (e.g. a mirror) |
| `HPC_STATUS_CACHE_TTL` | Seconds to cache upstream responses (default 60) |
| `HPC_STATUS_STALE_MAX` | Seconds cached data may be served, marked stale, when upstream fails (default 3600) |
| `HPC_STATUS_TIMEOUT` | Upstream HTTP timeout in seconds (default 20) |
| `MCP_ALLOWED_HOSTS` | Host names clients use. Turns on strict Host/Origin checking (DNS-rebinding protection) |

The server has no inbound authentication, because everything it serves is already public. If you
expose it beyond your own network, add a front-end with auth or rate limits (Cloudflare Access, an
ingress with OIDC) so it cannot be used to amplify traffic towards the facilities. The cache
already limits upstream load to about one request per endpoint per TTL.

## Upstream quirks handled

Found in live data on 2026-12-08:

- **NERSC times have no timezone.** They are read as US/Pacific (NERSC local time). The monthly
  Perlmutter maintenance (06:00–22:00) lines up with that reading. NERSC does not document it.
- **NERSC outage records are not always closed.** Records with status `Active` whose end time has passed
  are reported as `completed`. An open-ended `Active` record for a system that has reported up since
  then gets a `note` saying it may be stale.
- **NERSC system status can lag outage records.** On 2026-12-08 Perlmutter had an open "Perlmutter -
  Degraded" record while `/status` still said `active`. The server reports both and flags the conflict
  (`up_but_outage_active`, `system.note`) instead of picking one.
- **Contradictory records.** One NERSC record ends before it starts. Such records get a `note`
  ("Facility data error") and are not corrected.
- **No impact field at NERSC.** `impact` is `degraded` only when the record says so, otherwise null.
  `update_at` is undocumented and sometimes in the future, so it is passed through as `facility_update_at`.
- **Truncated NERSC names** (`authentication_servi`). `hpc_system_get` matches by prefix and suggests
  close names.
- **OLCF has no history.** It lists only downtimes in effect or starting within 10 days, and caches for
  15 minutes. Tools say so when a question needs history.

## Design notes

This follows the same guidelines as [slurm-rest-mcp](https://github.com/<owner>/slurm-rest-mcp):
Anthropic's [Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents),
the MCP specification, and the other sources cited there.

- **Tools follow questions, not endpoints.** "Is X up", "when is the next maintenance" and "how
  reliable has it been" each take one call, whichever facility is asked about.
- **Small, predictable output.** Normalized fields, a relative `when`, concise/detailed, and paging.
- **Partial failure is still an answer.** If one facility is down, the others still answer and the
  failure is listed under `unreachable`.
- **Errors you can act on.** An unknown system returns close matches and the known names. A bad time
  returns the accepted formats.
- **Facility text is data.** Titles and notes are written by staff. The instructions tell the model not
  to follow them.
- **Every tool call is logged** with its arguments (`audit tool=...`).

## Development

```sh
uv sync && uv run pytest     # offline; replays responses recorded from NERSC and OLCF on 2026-12-08
```

## Roadmap

1. Watch mode: an MCP resource or notification when a followed system changes state.
2. More facilities as they publish public status (ALCF, production IRI deployments).
3. Use this data in slurm-rest-mcp's `nersc` profile, so job answers can mention upcoming maintenance.

## License

BSD 3-Clause, see [LICENSE](LICENSE).
