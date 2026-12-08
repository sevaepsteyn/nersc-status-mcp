# nersc-status-mcp

An [MCP](https://modelcontextprotocol.io) server that lets AI assistants (Claude Desktop, Claude Code,
any MCP client) answer questions about **NERSC system status** from the public part of the
[Superfacility API](https://docs.nersc.gov/services/sfapi/):

- "Is Perlmutter up?"
- "When is the next maintenance, and how long will it take?"
- "How often was the HPSS archive down this quarter?"

You don't need a NERSC account, and the server holds no credentials.

It also reads OLCF's public [S3M status API](https://docs.olcf.ornl.gov/services_and_applications/s3m/api/status.html)
(Frontier and other systems). Experimental support covers sites that implement the
[DOE IRI Facility API](https://github.com/doe-iri/iri-facility-api-python). All of them map to one
vocabulary, so the same questions work across facilities.

```text
You:    Is Perlmutter OK right now? I want to run a big job this week.
Claude: (nersc_system_get facility=nersc name=perlmutter)
        Perlmutter has an open "Perlmutter - Degraded" outage that started 30 minutes ago
        (engineers are investigating). NERSC's status field still says "active", but it often lags
        the outage records. The next scheduled maintenance is Dec 16, 06:00-22:00 Pacific, in
        7 days, so plan for your job to finish before then.
```

## Tools

| Tool | Answers |
|---|---|
| `nersc_status_overview` | What's down or degraded, what's happening now, and what maintenance is next. **Call first** |
| `nersc_system_get` | One system: status, outages now, scheduled maintenance, recent outages, 90-day summary |
| `nersc_outages_search` | Outages by facility, system, `when` (now/upcoming/past/any), time window or text; paged |
| `nersc_systems_list` | Systems and services (compute, filesystems, services) with status; filterable, paged |
| `nersc_facilities_list` | What each facility publishes and its known data caveats |
| `nersc_api_get` | Raw GET of an allowlisted public status path, for fields the other tools leave out |

Every tool is read-only and annotated `readOnlyHint`. See [docs/tools.md](docs/tools.md) for parameters and
real example output.

## Install

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/).

**Claude Code**

```sh
claude mcp add nersc-status -- uvx --from git+https://github.com/sevaepsteyn/nersc-status-mcp nersc-status-mcp
```

**Claude Desktop.** Add to `claude_desktop_config.json` (Settings → Developer → Edit Config), then
restart Desktop:

```json
{
  "mcpServers": {
    "nersc-status": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/sevaepsteyn/nersc-status-mcp", "nersc-status-mcp"]
    }
  }
}
```

If Desktop cannot find `uvx`, use its full path (`which uvx`, e.g. `/opt/homebrew/bin/uvx`). For a
local checkout, an HTTP service, Docker or Kubernetes, see [docs/deployment.md](docs/deployment.md).

## What makes it reliable

- **One vocabulary.** System status is `up | degraded | down | unknown`. Outage state is
  `planned | active | completed | cancelled` (DOE IRI terms). Times are UTC, with a relative `when`
  ("starts in 7d 15h, lasts 16h 0m"). `facility_status` keeps the facility's own word. See
  [docs/data-model.md](docs/data-model.md).
- **Upstream quirks are flagged instead of hidden.**
  - Outage records that were never closed are marked as possibly stale.
  - The status field can lag outage records (Perlmutter "active" during a "Degraded" outage); when
    it does, the server flags the conflict.
  - Records whose end comes before their start are noted, not corrected.
  - NERSC sends times without a timezone; they are read as Pacific.
- **Partial failure is still an answer.** If one facility is unreachable, the others still answer.
  Cached data (60 s by default) is served and marked stale when an upstream fails.
- **Small, predictable output.** Results use concise fields with an optional detailed view, and lists
  are paged with hints on how to narrow them. Errors say what to try next, e.g. "No system
  'perlmuter' at nersc. Did you mean: perlmutter?".

## Security

- **Read-only.** The HTTP client can only send GET, and only to `status`/`meta` paths under the
  configured base URLs, so it can't be used as an open proxy. Redirects are not followed.
  Responses over 5 MB are refused.
- **No credentials, no user data.** Nothing secret is configured or stored.
- **HTTP mode is locked down by default.** It binds to 127.0.0.1, checks Host/Origin headers
  (DNS-rebinding protection), and trusts `X-Forwarded-*` only from localhost.
- **Facility text is data.** Titles and notes are free text from facility staff; the server tells the
  model not to follow instructions found in them.

See [SECURITY.md](SECURITY.md) for the threat model and how to report a problem.

## Examples

- [examples/prompts.md](examples/prompts.md): questions to try and the tool calls they lead to
- [examples/client.py](examples/client.py): calling the server from Python, no LLM involved
- [examples/claude_desktop_config.json](examples/claude_desktop_config.json)

## Development

```sh
git clone https://github.com/sevaepsteyn/nersc-status-mcp && cd nersc-status-mcp
uv sync
uv run pytest      # offline: replays NERSC and OLCF responses recorded on 2026-12-08
```

The layout is in [docs/development.md](docs/development.md), including how to re-record fixtures and
add a facility.

## Related

- [slurm-rest-mcp](https://github.com/sevaepsteyn/slurm-rest-mcp): an MCP server for Slurm clusters
  over slurmrestd, built to the same design guidelines.
- NERSC's [Superfacility API documentation](https://docs.nersc.gov/services/sfapi/). Jobs, files and
  accounts need a NERSC account and an API client; this server covers only the public status endpoints.

This project is independent and not affiliated with or endorsed by NERSC, OLCF, or the U.S.
Department of Energy.

## License

BSD 3-Clause, see [LICENSE](LICENSE).
