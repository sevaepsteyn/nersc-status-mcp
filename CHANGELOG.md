# Changelog

## 0.1.0 (unreleased)

First public release.

- Tools: `nersc_status_overview`, `nersc_system_get`, `nersc_outages_search`, `nersc_systems_list`,
  `nersc_facilities_list`, `nersc_api_get`.
- Facilities: NERSC Superfacility API `/status` (public), OLCF S3M `/status` (public), DOE IRI Facility
  API (experimental).
- Normalized IRI-style vocabulary, UTC times, relative `when`.
- Flags NERSC data quirks: unclosed records, status/outage disagreements, contradictory times, naive timezones.
- GET-only client with path allowlist, response cap, TTL cache and stale fallback.
- stdio and Streamable HTTP (Host/Origin checking on by default); Dockerfile; Kubernetes manifest.
