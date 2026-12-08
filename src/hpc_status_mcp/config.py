"""Configuration from environment variables (12-factor; maps directly onto a k8s Deployment).

  HPC_STATUS_FACILITIES     Comma-separated built-in facilities to enable. Default "nersc,olcf".
                            nersc = NERSC Superfacility API /status (public)
                            olcf  = OLCF S3M /status (public)
  HPC_STATUS_IRI            Extra facilities that speak the DOE IRI Facility API, as
                            "name=https://host/api/v1,other=https://...". Experimental: written against
                            the ESnet/doe-iri reference examples; no public production deployment was found.
  HPC_STATUS_NERSC_URL      Override the NERSC base URL (default https://api.nersc.gov/api/v1.2).
  HPC_STATUS_OLCF_URL       Override the OLCF base URL (default https://s3m.olcf.ornl.gov/olcf/v1alpha).
  HPC_STATUS_CACHE_TTL      Seconds to cache upstream responses (default 60). OLCF caches 15 min itself.
  HPC_STATUS_STALE_MAX      Seconds a cached response may be served, marked stale, when upstream fails
                            (default 3600).
  HPC_STATUS_TIMEOUT        HTTP timeout seconds (default 20).
  MCP_ALLOWED_HOSTS         Comma-separated Host headers accepted in HTTP mode (DNS-rebinding protection).

There is no inbound authentication: every upstream endpoint is public, and the server holds no
credentials and no per-user data. Put it behind your own auth if you want to restrict who calls it.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field

NERSC_URL = "https://api.nersc.gov/api/v1.2"
OLCF_URL = "https://s3m.olcf.ornl.gov/olcf/v1alpha"
BUILTIN = ("nersc", "olcf")


def _env(name: str, default: str | None = None) -> str | None:
    v = os.environ.get(name)
    return v if v not in (None, "") else default


@dataclass(frozen=True)
class Config:
    facilities: tuple[str, ...] = BUILTIN
    iri: dict[str, str] = field(default_factory=dict)
    nersc_url: str = NERSC_URL
    olcf_url: str = OLCF_URL
    cache_ttl: float = 60.0
    stale_max: float = 3600.0
    timeout: float = 20.0
    allowed_hosts: list[str] = field(default_factory=list)

    @classmethod
    def from_env(cls) -> Config:
        facilities = tuple(f.strip().lower() for f in (_env("HPC_STATUS_FACILITIES", ",".join(BUILTIN)) or "").split(",")
                           if f.strip())
        iri: dict[str, str] = {}
        for item in (_env("HPC_STATUS_IRI", "") or "").split(","):
            if not item.strip():
                continue
            name, sep, url = item.partition("=")
            if not sep or not name.strip() or not url.strip().startswith(("http://", "https://")):
                raise SystemExit(f"HPC_STATUS_IRI entry {item!r} must look like name=https://host/api/v1")
            iri[name.strip().lower()] = url.strip().rstrip("/")
        cfg = cls(
            facilities=facilities,
            iri=iri,
            nersc_url=(_env("HPC_STATUS_NERSC_URL", NERSC_URL) or NERSC_URL).rstrip("/"),
            olcf_url=(_env("HPC_STATUS_OLCF_URL", OLCF_URL) or OLCF_URL).rstrip("/"),
            cache_ttl=float(_env("HPC_STATUS_CACHE_TTL", "60")),
            stale_max=float(_env("HPC_STATUS_STALE_MAX", "3600")),
            timeout=float(_env("HPC_STATUS_TIMEOUT", "20")),
            allowed_hosts=[h.strip() for h in (_env("MCP_ALLOWED_HOSTS", "") or "").split(",") if h.strip()],
        )
        cfg.validate()
        return cfg

    def validate(self) -> None:
        unknown = [f for f in self.facilities if f not in BUILTIN]
        if unknown:
            raise SystemExit(f"Unknown facility {unknown}; built-ins are {', '.join(BUILTIN)}. "
                             "Add IRI-compatible facilities with HPC_STATUS_IRI.")
        clash = set(self.iri) & set(self.facilities)
        if clash:
            raise SystemExit(f"HPC_STATUS_IRI names {sorted(clash)} clash with built-in facilities")
        if not self.facilities and not self.iri:
            raise SystemExit("No facilities enabled: set HPC_STATUS_FACILITIES and/or HPC_STATUS_IRI")
