# Tools

All tools are read-only. Outputs below are real responses, generated from the NERSC data recorded
in `tests/fixtures/` (2026-12-08 22:25 UTC) and trimmed where marked `…`.

Every response starts with:

| Field | Meaning |
|---|---|
| `as_of` | When the answer was computed (UTC) |
| `max_cache_age_s` | Age of the oldest upstream response used, in seconds |
| `stale`, `warning` | Present only when a facility was unreachable and cached data was used |
| `unreachable` | Present only when some facilities failed; the others still answer |

Paged tools also return `total`, `returned`, `items`, and, when there is more, `next_offset` and a
`hint` on how to narrow.

---

## `nersc_status_overview`

Start here. For each facility it returns systems by status, systems that are not up, systems that
report up while an outage record is active, outages happening now, and the next five maintenance
windows.

| Parameter | Default | |
|---|---|---|
| `facility` | all | `nersc`, `olcf`, or a configured IRI facility |

```json
{
  "as_of": "2026-12-08T22:25:00Z",
  "facilities": [{
    "facility": "nersc",
    "systems_by_status": {"up": 19},
    "not_up": [],
    "up_but_outage_active": ["perlmutter", "container_runtimes"],
    "outages_now": [
      {"systems": ["perlmutter"], "title": "Perlmutter - Degraded", "start": "2026-12-08T21:55:00Z",
       "end": null, "state": "active", "when": "started 30m ago, no end time"},
      {"systems": ["helpportal"], "title": "help.nersc.gov is unavailable", "start": "2026-11-23T13:00:08Z",
       "end": null, "state": "active", "when": "started 15d 9h ago, no end time",
       "note": "helpportal has reported 'up' since 2026-11-24T01:25:53Z; this record may not have been closed upstream."}
    ],
    "next_maintenance": [
      {"systems": ["archive"], "title": "HPSS Archive - Planned Maintenance",
       "start": "2026-12-09T17:00:00Z", "end": "2026-12-09T23:00:00Z", "state": "planned",
       "when": "starts in 18h 35m, lasts 6h 0m"},
      {"systems": ["perlmutter"], "title": "Perlmutter Monthly Maintenance",
       "start": "2026-12-16T14:00:00Z", "end": "2026-12-17T06:00:00Z", "state": "planned",
       "when": "starts in 7d 15h, lasts 16h 0m"}
    ],
    "more_planned": 1
  }]
}
```

## `nersc_system_get`

One system. Returns its status, notes, outages now, all scheduled maintenance and, for facilities
that publish history, recent outages and a 90-day summary.

| Parameter | Default | |
|---|---|---|
| `facility` | required | |
| `name` | required | Case-insensitive. Truncated NERSC names match by prefix (`authentication_service` → `authentication_servi`) |
| `recent_outages` | 5 | Past outages to include, newest first (0–50) |

```json
{
  "system": {
    "facility": "nersc", "name": "perlmutter", "description": "Perlmutter", "type": "compute",
    "status": "up", "facility_status": "active", "status_text": "System is active",
    "updated_at": "2026-12-01T19:30:00Z", "notes": [],
    "note": "Reported up ('active'), but an outage record is active (see outages_now). The two sources disagree; check the outage details."
  },
  "outages_now": [{
    "title": "Perlmutter - Degraded", "start": "2026-12-08T21:55:00Z", "end": null, "state": "active",
    "when": "started 30m ago, no end time",
    "details": "Perlmutter is currently degraded, engineers are investigating.",
    "impact": "degraded", "facility_status": "Active", "facility_update_at": "2026-12-08T23:00:00Z"
  }],
  "scheduled": [{
    "title": "Perlmutter Monthly Maintenance", "start": "2026-12-16T14:00:00Z", "end": "2026-12-17T06:00:00Z",
    "state": "planned", "when": "starts in 7d 15h, lasts 16h 0m",
    "details": "NERSC engineers will be performing a monthly scheduled maintenance.",
    "kind": "planned", "facility_status": "Planned"
  }, "…"],
  "recent_outages": [
    {"title": "Perlmutter - Degraded", "start": "2026-12-02T17:33:00Z", "end": "2026-12-02T18:27:00Z",
     "state": "completed", "when": "ended 6d 3h ago, lasted 54m"}, "…"],
  "last_90_days": {"outages": 10, "hours_in_outage": 71.0}
}
```

`hours_in_outage` counts time under any outage record, including degraded periods and maintenance. It
is not the same as hard downtime.

An unknown name returns an error that suggests close matches and lists the known names:

```text
No system 'perlmuter' at nersc. Did you mean: perlmutter, jupyter? Known: perlmutter, global_common, …
```

## `nersc_outages_search`

Outage and maintenance records. Upcoming results are soonest first; past results are newest first.

| Parameter | Default | |
|---|---|---|
| `facility` | all | |
| `system` | – | Exact system name |
| `when` | `now_or_upcoming` | `now`, `upcoming`, `now_or_upcoming`, `past`, `any` |
| `start`, `end` | – | Only outages overlapping the window. ISO-8601 (`2026-12-01`, `2026-12-01T00:00:00Z`) or relative (`now-30days`, `now+2weeks`) |
| `text` | – | Case-insensitive substring of title or details |
| `include_cancelled` | false | |
| `limit`, `offset` | 25, 0 | |
| `response_format` | `concise` | `detailed` adds details, kind, impact, facility_status… |

`nersc_outages_search facility=nersc system=archive when=past limit=2`:

```json
{
  "total": 80, "returned": 2, "next_offset": 2,
  "hint": "78 more. Narrow with facility, system, start/end or text.",
  "items": [
    {"systems": ["archive"], "title": "HPSS Archive - Planned Maintenance",
     "start": "2026-12-02T17:00:00Z", "end": "2026-12-02T20:08:00Z", "state": "completed",
     "when": "ended 6d 2h ago, lasted 3h 8m"},
    {"systems": ["archive"], "title": "HPSS Archive Degraded",
     "start": "2026-11-30T20:42:00Z", "end": "2026-12-07T23:00:00Z", "state": "completed",
     "when": "ended 23h 25m ago, lasted 7d 2h"}
  ]
}
```

When `when` is `past` or `any` and a facility has no history (OLCF), the response includes
`"note": "No outage history from: olcf."`.

## `nersc_systems_list`

| Parameter | Default | |
|---|---|---|
| `facility` | all | |
| `status` | – | `up`, `degraded`, `down`, `unknown`, or `not_up` |
| `type` | – | As the facility names it: NERSC uses `compute`, `filesystem`, `service` |
| `name_contains` | – | Substring of name or description |
| `limit`, `offset`, `response_format` | 50, 0, concise | |

`nersc_systems_list facility=nersc type=filesystem` returns `global_common`, `community_filesystem`,
`global_homes`, `archive` and `regent`, each with its status.

## `nersc_facilities_list`

Makes no upstream calls. For each facility it returns the API base URL, documentation, whether
outage history is published, how far ahead maintenance is listed, and known caveats. Use it before
answering a question that depends on coverage.

## `nersc_api_get`

A raw GET for fields the curated tools leave out. Only these paths are allowed:

| Facility | Allowed paths | Useful examples |
|---|---|---|
| NERSC | `/status…`, `/meta…` (up to two more segments) | `/status/notes`, `/status/outages/planned`, `/meta/changelog` |
| OLCF | `/status…` | `/status/downtimes`, `/status/frontier` |
| IRI | `/status…`, `/facility…` | `/status/events`, `/facility/sites` |

Paths with `..`, `//`, query strings or other characters are rejected. Output over `max_chars`
(default 20 000) is truncated and comes with a hint.
