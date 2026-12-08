"""Offline tests: the facility APIs are replaced by respx routes serving real responses.

tests/fixtures/nersc and tests/fixtures/olcf were recorded on 2026-12-08, while Perlmutter had an
open 'Degraded' record. tests/fixtures/iri holds the ESnet IRI reference examples."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
import respx

from nersc_status_mcp.config import NERSC_URL, OLCF_URL, Config
from nersc_status_mcp.server import build_facilities, create_server

FIX = Path(__file__).parent / "fixtures"
IRI_URL = "https://iri.test/api/v1"
NOW = datetime(2026, 12, 8, 22, 25, tzinfo=timezone.utc)  # just after recording

# OLCF had no downtimes when recorded; this one follows the example in OLCF's docs.
OLCF_DOWNTIME = {
    "resourceName": "frontier", "status": "UNAVAILABLE", "start": "2026-12-10T13:00:00Z",
    "end": "2026-12-10T21:00:00Z", "description": "Compute system hardware maintenance",
    "attributes": {"scheduled": True, "reboot": True}, "updatedAt": "2026-12-01T13:40:29Z",
}


def fixture(facility: str, name: str):
    return json.loads((FIX / facility / f"{name}.json").read_text())


@pytest.fixture
def upstream():
    with respx.mock(assert_all_called=False) as r:
        for path, name in [("/status", "status"), ("/status/perlmutter", "status_perlmutter"),
                           ("/status/outages", "status_outages"),
                           ("/status/outages/planned", "status_outages_planned"),
                           ("/status/notes", "status_notes")]:
            r.get(NERSC_URL + path).mock(return_value=httpx.Response(200, json=fixture("nersc", name)))
        r.get(NERSC_URL + "/status/nope").mock(return_value=httpx.Response(
            404, json={"detail": "Resource <nope> dos not exist or does not have any events"}))
        r.get(OLCF_URL + "/status").mock(return_value=httpx.Response(200, json=fixture("olcf", "status")))
        r.get(OLCF_URL + "/status/downtimes").mock(return_value=httpx.Response(200, json={"downtimes": []}))
        r.get(OLCF_URL + "/status/downtimes/upcoming").mock(
            return_value=httpx.Response(200, json={"downtimes": [OLCF_DOWNTIME]}))
        for name in ("resources", "incidents", "events"):
            r.get(f"{IRI_URL}/status/{name}").mock(return_value=httpx.Response(200, json=fixture("iri", name)))
        yield r


def make_cfg(**kw) -> Config:
    return Config(**({"iri": {"esnet": IRI_URL}} | kw))


@pytest.fixture
def server(upstream):
    cfg = make_cfg()
    return create_server(cfg, build_facilities(cfg), now=lambda: NOW)
