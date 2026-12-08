# Questions to try

These are typical questions and the tool calls a model usually makes for them. The answers depend on
live data.

| Question | Usual tool calls |
|---|---|
| "Is NERSC up?" / "Anything down at NERSC right now?" | `nersc_status_overview facility=nersc` |
| "Is Perlmutter OK? I want to run a long job this week." | `nersc_system_get facility=nersc name=perlmutter` |
| "When is the next Perlmutter maintenance and how long is it?" | `nersc_system_get …` or `nersc_outages_search system=perlmutter when=upcoming` |
| "What maintenance is coming up in the next two weeks, at NERSC and OLCF?" | `nersc_outages_search when=upcoming end=now+14days` |
| "How reliable has the HPSS archive been lately?" | `nersc_system_get facility=nersc name=archive recent_outages=10` |
| "List every Perlmutter outage since October." | `nersc_outages_search system=perlmutter when=past start=2026-10-01` (then page with `offset`) |
| "Which NERSC filesystems are there, and are they all up?" | `nersc_systems_list facility=nersc type=filesystem` |
| "Is Frontier up?" | `nersc_system_get facility=olcf name=frontier` |
| "Did OLCF have outages last month?" | `nersc_facilities_list` → OLCF publishes no history, and the model should say so |
| "Show me NERSC's raw status notes." | `nersc_api_get facility=nersc path=/status/notes` |

## Things a good answer mentions

- Times converted to the user's timezone. Tools return UTC plus a relative `when`.
- A system that reports `up` while an outage record is active (`up_but_outage_active`, `system.note`).
  Trust the outage record over the status field.
- Records flagged with a `note` (possibly stale, or contradictory times).
- Coverage limits: OLCF lists only the next 10 days and has no history.
