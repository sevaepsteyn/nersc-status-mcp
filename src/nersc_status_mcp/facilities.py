"""Facility adapters: each turns one public status API into the same small model.

The shared vocabulary follows the DOE IRI Facility API (status/resources, status/incidents):

  System  facility, name, description, type, status (up|degraded|down|unknown), facility_status
          (the facility's own word), updated_at, notes
  Outage  facility, systems, title, details, start, end, state (planned|active|completed|cancelled),
          kind (planned|unplanned|None when the facility does not say), impact, facility_status

All times are returned as UTC ISO-8601 ("...Z").
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo

from .client import Fetched, GetClient, NotFound, UpstreamError

STATES = ("planned", "active", "completed", "cancelled")


@dataclass
class Trace:
    """Collects freshness info for every upstream response a tool used."""
    fetched: list[tuple[str, Fetched]] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        stale = sorted({f for f, x in self.fetched if x.stale})
        out: dict[str, Any] = {"max_cache_age_s": round(max((x.age_s for _, x in self.fetched), default=0.0))}
        if stale:
            out["stale"] = stale
            out["warning"] = (f"{', '.join(stale)} could not be reached; showing cached data. "
                              "Status may have changed since.")
        return out


def utc(value: Any, naive_tz: ZoneInfo | None = None) -> datetime | None:
    """Parse ISO-8601. Naive values are interpreted in naive_tz (facility local time), else UTC."""
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=naive_tz or timezone.utc)
    return dt.astimezone(timezone.utc)


def iso(dt: datetime | None) -> str | None:
    return dt.isoformat(timespec="seconds").replace("+00:00", "Z") if dt else None


def classify(start: datetime | None, end: datetime | None, now: datetime) -> str:
    """Planned / active / completed by the clock alone."""
    if end and end <= now:
        return "completed"
    if start and start > now:
        return "planned"
    return "active"


def checked(o: dict) -> dict:
    """Flag records whose times contradict each other instead of silently fixing them."""
    if o.get("start") and o.get("end") and o["end"] < o["start"]:
        o["note"] = "Facility data error: end time is before start time."
    return o


class Facility:
    key: str = ""
    label: str = ""
    api: str = ""
    docs: str = ""
    history: bool = False  # can list past outages
    upcoming_horizon_days: int | None = None  # None = whatever the facility has scheduled
    caveats: tuple[str, ...] = ()
    raw_paths: re.Pattern = re.compile(r"$^")

    def __init__(self, http: GetClient):
        self.http = http

    async def get(self, path: str, trace: Trace) -> Any:
        f = await self.http.get(path)
        trace.fetched.append((self.key, f))
        return f.data

    def describe(self) -> dict[str, Any]:
        return {"facility": self.key, "name": self.label, "api": self.http.base_url, "docs": self.docs,
                "outage_history": self.history,
                "upcoming_horizon_days": self.upcoming_horizon_days, "caveats": list(self.caveats)}

    async def systems(self, trace: Trace) -> list[dict]:
        raise NotImplementedError

    async def outages(self, trace: Trace, now: datetime) -> list[dict]:
        raise NotImplementedError


# ---------------------------------------------------------------- NERSC Superfacility API


class Nersc(Facility):
    key = "nersc"
    label = "NERSC"
    docs = "https://docs.nersc.gov/services/sfapi/"
    history = True
    tz = ZoneInfo("America/Los_Angeles")
    caveats = (
        "NERSC sends times without a timezone; they are read as US/Pacific (NERSC local time).",
        "Some outage records stay 'Active' after their end time; those are reported as completed "
        "with facility_status 'Active'.",
        "System names are NERSC's identifiers and can be truncated (e.g. 'authentication_servi').",
    )
    raw_paths = re.compile(r"/(status|meta)(/[A-Za-z0-9_.-]+){0,2}")
    _STATUS = {"active": "up", "degraded": "degraded", "unavailable": "down", "other": "unknown"}
    _STATE = {"planned": "planned", "active": "active", "extended": "active",
              "completed": "completed", "cancelled": "cancelled"}

    async def systems(self, trace: Trace) -> list[dict]:
        rows = await self.get("/status", trace)
        return [self._system(s) for s in rows if isinstance(s, dict)]

    def _system(self, s: dict) -> dict:
        raw = str(s.get("status") or "")
        return {
            "facility": self.key,
            "name": s.get("name"),
            "description": s.get("full_name") or s.get("name"),
            "type": s.get("system_type"),
            "status": self._STATUS.get(raw.lower(), "unknown"),
            "facility_status": raw,
            "status_text": s.get("description"),
            "updated_at": iso(utc(s.get("updated_at"), self.tz)),
            "notes": [n for n in (s.get("notes") or []) if n],
        }

    async def outages(self, trace: Trace, now: datetime) -> list[dict]:
        # /status/outages holds the full history plus planned and active records, grouped per system
        # (/status/outages/planned is a subset), so one cached request answers every question.
        groups = await self.get("/status/outages", trace)
        out: list[dict] = []
        seen: set = set()
        for g in groups:
            for o in g if isinstance(g, list) else [g]:
                k = (o.get("name"), o.get("start_at"), o.get("end_at"), o.get("description"))
                if k in seen:
                    continue
                seen.add(k)
                out.append(self._outage(o, now))
        return out

    def _outage(self, o: dict, now: datetime) -> dict:
        raw = str(o.get("status") or "")
        start, end = utc(o.get("start_at"), self.tz), utc(o.get("end_at"), self.tz)
        state = self._STATE.get(raw.lower()) or classify(start, end, now)
        if state in ("planned", "active"):
            state = classify(start, end, now)  # the clock wins over a record nobody closed
        text = f"{o.get('description') or ''} {o.get('notes') or ''}".lower()
        overran = raw.lower() == "active" and state == "completed"
        return checked({
            "facility": self.key,
            "systems": [o.get("name")],
            "title": o.get("description"),
            "details": o.get("notes"),
            "start": iso(start),
            "end": iso(end),
            "state": state,
            "kind": "planned" if raw.lower() == "planned" else None,
            # NERSC records carry no impact field; only "degraded" is stated reliably in the text.
            "impact": "degraded" if "degraded" in text else None,
            "facility_status": raw,
            # NERSC's update_at is undocumented and is sometimes in the future (a promised update time?).
            "facility_update_at": iso(utc(o.get("update_at"), self.tz)),
            "ticket": o.get("swo"),
        } | ({"note": "Still marked Active upstream after its end time; reported as completed. If the work "
                      "ran long, the facility did not update the end time."} if overran else {}))


# ---------------------------------------------------------------- OLCF S3M


class Olcf(Facility):
    key = "olcf"
    label = "OLCF"
    docs = "https://docs.olcf.ornl.gov/services_and_applications/s3m/api/status.html"
    history = False
    upcoming_horizon_days = 10
    caveats = (
        "OLCF only publishes current downtimes and those starting within 10 days; there is no history.",
        "OLCF caches status for 15 minutes.",
        "Only resources exposed through S3M are listed.",
    )
    raw_paths = re.compile(r"/status(/[A-Za-z0-9_.-]+){0,2}")
    _STATUS = {"operational": "up", "degraded": "degraded", "unavailable": "down", "down": "down",
               "offline": "down", "maintenance": "down"}

    async def systems(self, trace: Trace) -> list[dict]:
        data = await self.get("/status", trace)
        return [self._system(r) for r in (data.get("resources") or [])]

    def _system(self, r: dict) -> dict:
        raw = str(r.get("status") or "")
        return {
            "facility": self.key,
            "name": r.get("name"),
            "description": r.get("description"),
            "type": r.get("systemType"),
            "status": self._STATUS.get(raw.lower(), "unknown"),
            "facility_status": raw,
            "updated_at": r.get("retrievedAt"),
            "notes": [f"{k}: {v}" for k, v in (r.get("annotations") or {}).items()],
            "security_enclave": r.get("securityEnclave"),
            "publishes_downtimes": r.get("downtimeScheduleAvailable"),
        }

    async def outages(self, trace: Trace, now: datetime) -> list[dict]:
        current = (await self.get("/status/downtimes", trace)).get("downtimes") or []
        upcoming = (await self.get("/status/downtimes/upcoming", trace)).get("downtimes") or []
        out, seen = [], set()
        for d in [*current, *upcoming]:
            k = (d.get("resourceName"), d.get("start"), d.get("end"), d.get("description"))
            if k not in seen:
                seen.add(k)
                out.append(self._outage(d, now))
        return out

    def _outage(self, d: dict, now: datetime) -> dict:
        start, end = utc(d.get("start")), utc(d.get("end"))
        attrs = d.get("attributes") or {}
        raw = str(d.get("status") or "")
        sched = attrs.get("scheduled")
        return checked({
            "facility": self.key,
            "systems": [d.get("resourceName")],
            "title": d.get("description"),
            "details": ", ".join(f"{k}={v}" for k, v in attrs.items() if k != "scheduled") or None,
            "start": iso(start),
            "end": iso(end),
            "state": classify(start, end, now),
            "kind": None if sched is None else ("planned" if sched else "unplanned"),
            "impact": self._STATUS.get(raw.lower(), "unknown"),
            "facility_status": raw,
            "updated_at": d.get("updatedAt"),
        })


# ---------------------------------------------------------------- DOE IRI Facility API (experimental)


class Iri(Facility):
    label = "IRI"
    docs = "https://github.com/doe-iri/iri-facility-api-python"
    history = True
    caveats = ("IRI support is experimental: written against the reference examples, not a production API.",)
    raw_paths = re.compile(r"/(status|facility)(/[A-Za-z0-9_.-]+){0,2}")
    _RESOLUTION = {"completed": "completed", "cancelled": "cancelled"}

    def __init__(self, http: GetClient, key: str):
        super().__init__(http)
        self.key = key
        self.label = key.upper()

    async def systems(self, trace: Trace) -> list[dict]:
        return [self._system(r) for r in _items(await self.get("/status/resources", trace))]

    def _system(self, r: dict) -> dict:
        raw = str(r.get("current_status") or "")
        return {
            "facility": self.key,
            "name": r.get("short_name") or r.get("name"),
            "description": r.get("description") or r.get("name"),
            "type": r.get("resource_type") or r.get("type"),
            "status": raw if raw in ("up", "degraded", "down") else "unknown",
            "facility_status": raw,
            "updated_at": iso(utc(r.get("last_modified"))),
            "notes": [],
            "group": r.get("group"),
            "id": r.get("id"),
        }

    async def outages(self, trace: Trace, now: datetime) -> list[dict]:
        resources = {r.get("id"): (r.get("short_name") or r.get("name"))
                     for r in _items(await self.get("/status/resources", trace))}
        return [self._outage(i, resources, now) for i in _items(await self.get("/status/incidents", trace))]

    def _outage(self, i: dict, resources: dict, now: datetime) -> dict:
        start, end = utc(i.get("start")), utc(i.get("end"))
        res = str(i.get("resolution") or "")
        ids = [h.rstrip("/").rsplit("/", 1)[-1] for h in _links(i, "impacts")] + list(i.get("resource_ids") or [])
        return checked({
            "facility": self.key,
            "systems": [resources.get(x, x) for x in dict.fromkeys(ids)],
            "title": i.get("name"),
            "details": i.get("description"),
            "start": iso(start),
            "end": iso(end),
            "state": self._RESOLUTION.get(res) or classify(start, end, now),
            "kind": i.get("type") if i.get("type") in ("planned", "unplanned") else None,
            "impact": i.get("status") if i.get("status") in ("up", "degraded", "down") else "unknown",
            "facility_status": res,
            "updated_at": iso(utc(i.get("last_modified"))),
        })


def _items(data: Any) -> list[dict]:
    if isinstance(data, list):
        return [x for x in data if isinstance(x, dict)]
    if isinstance(data, dict):  # paged or HAL-wrapped collections
        for k in ("items", "resources", "incidents", "data"):
            if isinstance(data.get(k), list):
                return _items(data[k])
        emb = data.get("_embedded")
        if isinstance(emb, dict):
            for v in emb.values():
                if isinstance(v, list):
                    return _items(v)
    return []


def _links(obj: dict, rel: str) -> list[str]:
    """hrefs for a relation, from a links list ([{rel, href}]) or HAL _links ({rel: {href}|[...]})."""
    out = [l.get("href", "") for l in obj.get("links") or [] if isinstance(l, dict) and l.get("rel") == rel]
    hal = obj.get("_links") or {}
    for k, v in hal.items() if isinstance(hal, dict) else []:
        if k.split(":")[-1] == rel:
            out += [x.get("href", "") for x in (v if isinstance(v, list) else [v]) if isinstance(x, dict)]
    return [h for h in out if h]


__all__ = ["checked", "Facility", "Nersc", "Olcf", "Iri", "Trace", "NotFound", "UpstreamError", "STATES", "iso", "utc"]
