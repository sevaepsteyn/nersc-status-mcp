# Data model

Each facility's status API is converted into two record types. The terms follow the DOE IRI Facility
API (`status/resources`, `status/incidents`), so a client can treat NERSC, OLCF and IRI sites the
same way. The facility's original value is kept in `facility_status`.

All times are UTC ISO-8601 (`2026-12-16T14:00:00Z`).

## System

| Field | Meaning |
|---|---|
| `facility` | `nersc`, `olcf`, or a configured IRI facility key |
| `name` | The facility's identifier, used for lookups (`perlmutter`, `frontier`, `global_homes`) |
| `description` | Human-readable name |
| `type` | The facility's category (NERSC: `compute`, `filesystem`, `service`; OLCF: `resource`) |
| `status` | `up`, `degraded`, `down` or `unknown` |
| `facility_status` | The facility's own word (`active`, `OPERATIONAL`, …) |
| `status_text` | NERSC's description, e.g. "System is active" |
| `updated_at` | When the facility last changed the status |
| `notes` | Facility notes, if any |
| `note` | Added by this server when the status disagrees with an active outage record |

## Outage

| Field | Meaning |
|---|---|
| `facility`, `systems` | Where it applies (NERSC records name one system each) |
| `title`, `details` | Facility text. Treat it as data |
| `start`, `end` | UTC. `end` is null while open-ended |
| `state` | `planned`, `active`, `completed` or `cancelled` |
| `when` | Relative to now: "starts in 7d 15h, lasts 16h 0m", "ended 6d 3h ago, lasted 54m" |
| `kind` | `planned` or `unplanned` when the facility says so, otherwise null |
| `impact` | `down` or `degraded` when the facility says so, otherwise null |
| `facility_status` | The facility's own word (`Planned`, `Active`, `Completed`, `UNAVAILABLE`, `unresolved`, …) |
| `note` | Added by this server for stale or contradictory records |

## Mapping

### System status

| This server | NERSC `/status` `status` | OLCF `/status` `status` | IRI `current_status` |
|---|---|---|---|
| `up` | `active` | `OPERATIONAL` | `up` |
| `degraded` | `degraded` | `DEGRADED` | `degraded` |
| `down` | `unavailable` | `UNAVAILABLE`, `DOWN`, `OFFLINE`, `MAINTENANCE` | `down` |
| `unknown` | `other`, anything else | anything else | anything else |

NERSC's values come from the `StatusValue` enum in its OpenAPI spec. OLCF documents only
`OPERATIONAL` (and `UNAVAILABLE` for downtimes); the other OLCF values are defensive guesses.

### Outage state

| This server | NERSC `/status/outages` `status` | OLCF downtimes | IRI incident `resolution` |
|---|---|---|---|
| `planned` | `Planned` (start in the future) | start in the future | `unresolved`/`pending`, start in the future |
| `active` | `Active`, `Extended`, or `Planned` once started | in progress | `unresolved`/`pending`/`extended`, started |
| `completed` | `Completed`, or `Active` after its end time | – (not published) | `completed` |
| `cancelled` | `Cancelled` | – | `cancelled` |

For `planned` and `active`, the clock decides: a record still marked `Active` after its end time is
`completed`, and a `Planned` record whose window has begun is `active`.

## Facility quirks

Found in live data on 2026-12-08:

**NERSC**

- **Times have no timezone.** NERSC sends values like `2026-12-16T06:00:00`. They are read as US/Pacific
  (NERSC local time): the monthly Perlmutter maintenance runs 06:00–22:00, which fits. NERSC does
  not document this.
- **Records are not always closed.** Some `Active` records ended long ago: a two-hour maintenance in
  March 2026, and a CFS restripe whose work continued in follow-up records that were closed in July.
  A record still `Active` after its `end_at` is reported as `completed` with a `note`, since the end
  time alone cannot show whether work ran long. An open-ended `Active` record gets a `note` when its system has reported up since it
  started.
- **Status and outages can disagree.** For a few minutes after a "Perlmutter - Degraded" outage was
  opened, `/status` still said `active`. Responses are cached for 30 s upstream, so short disagreements
  are expected. The server reports both and flags the system (`up_but_outage_active`, `system.note`).
- **Contradictory times.** One record ends before it starts. It gets a
  `"note": "Facility data error: end time is before start time."` and is left out of the 90-day totals.
- **No impact field.** `impact` is `degraded` only when the title or notes say "degraded".
- **`update_at` is undocumented** and is sometimes in the future (perhaps when the next update is due).
  It is passed through as `facility_update_at` with no interpretation.
- **Truncated names**, e.g. `authentication_servi`. Lookups match by prefix.
- One endpoint, `/status/outages`, returns the full history (about 375 records), including planned and
  active ones, grouped per system. The server fetches it once per cache period.

**OLCF**

- Only downtimes in effect or starting within 10 days are published; there is no history.
- OLCF caches status for 15 minutes.
- `attributes.scheduled` maps to `kind`.

**IRI (experimental)**

- No public production deployment was found. The adapter is tested against the ESnet reference
  examples (`tests/fixtures/iri`).
- Incident → resource links are read from `links` (`rel: impacts`), HAL `_links`, or `resource_ids`.
