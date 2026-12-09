from __future__ import annotations

import re

import httpx
import pytest
from fastmcp import Client

from nersc_status_mcp.client import GetClient, UpstreamError
from nersc_status_mcp.config import NERSC_URL, OLCF_URL, Config
from nersc_status_mcp.server import build_facilities, create_server

from .conftest import NOW, make_cfg


async def call(server, tool, **args):
    async with Client(server) as c:
        r = await c.call_tool(tool, args, raise_on_error=False)
        return r.is_error, (r.structured_content if not r.is_error else r.content[0].text)


async def test_tools_listed_read_only(server):
    async with Client(server) as c:
        tools = await c.list_tools()
    assert {t.name for t in tools} == {"nersc_status_overview", "nersc_facilities_list", "nersc_systems_list",
                                       "nersc_system_get", "nersc_outages_search", "nersc_api_get"}
    assert all(t.annotations.read_only_hint for t in tools)


async def test_overview(server):
    err, out = await call(server, "nersc_status_overview")
    assert not err, out
    by = {f["facility"]: f for f in out["facilities"]}
    assert set(by) == {"nersc", "olcf", "esnet"}
    n = by["nersc"]
    assert n["systems_by_status"] == {"up": 19} and n["not_up"] == []
    # NERSC times are US/Pacific: 2026-12-09 09:00 PST = 17:00 UTC.
    assert n["next_maintenance"][0]["systems"] == ["archive"]
    assert n["next_maintenance"][0]["start"] == "2026-12-09T17:00:00Z"
    # Old 'Active' records whose end passed are not "now"; an open-ended one for a system that has
    # reported up since is flagged; a fresh one for a system still reported up is surfaced.
    now = {o["systems"][0]: o for o in n["outages_now"]}
    assert set(now) == {"perlmutter", "container_runtimes", "helpportal"}
    assert "may not have been closed" in now["helpportal"]["note"]
    assert "note" not in now["perlmutter"]
    assert n["up_but_outage_active"] == ["perlmutter", "container_runtimes"]
    assert by["olcf"]["next_maintenance"][0]["systems"] == ["frontier"]


async def test_system_get_perlmutter(server):
    err, out = await call(server, "nersc_system_get", facility="nersc", name="Perlmutter")
    assert not err, out
    assert out["system"]["status"] == "up" and out["system"]["facility_status"] == "active"
    s = out["scheduled"]
    assert [o["start"] for o in s] == ["2026-12-16T14:00:00Z", "2027-01-11T14:00:00Z"]
    assert s[0]["when"] == "starts in 7d 15h, lasts 16h 0m" and s[0]["kind"] == "planned"
    assert "outage record is active" in out["system"]["note"]
    [deg] = out["outages_now"]
    assert deg["title"] == "Perlmutter - Degraded" and deg["impact"] == "degraded" and deg["end"] is None
    assert deg["when"] == "started 30m ago, no end time"
    assert len(out["recent_outages"]) == 5
    starts = [o["start"] for o in out["recent_outages"]]
    assert starts == sorted(starts, reverse=True)
    assert set(out["last_90_days"]) == {"outages", "hours_in_outage"}


async def test_system_get_olcf_has_no_history(server):
    err, out = await call(server, "nersc_system_get", facility="olcf", name="frontier")
    assert not err, out
    assert out["scheduled"][0]["kind"] == "planned" and out["scheduled"][0]["impact"] == "down"
    assert "does not publish" in out["history"] and out["scheduled_horizon_days"] == 10


async def test_system_name_matching(server):
    err, out = await call(server, "nersc_system_get", facility="nersc", name="authentication_service")
    assert not err and out["system"]["name"] == "authentication_servi"
    err, msg = await call(server, "nersc_system_get", facility="nersc", name="perlmuter")
    assert err and "Did you mean: perlmutter" in msg
    err, msg = await call(server, "nersc_system_get", facility="ornl", name="x")
    assert err and "Configured: nersc, olcf, esnet" in msg


async def test_outages_past_search(server):
    err, out = await call(server, "nersc_outages_search", system="perlmutter", when="past",
                          start="now-180days", text="maintenance", limit=3)
    assert not err, out
    assert out["returned"] == 3 and "next_offset" in out
    assert all(o["state"] == "completed" for o in out["items"])
    starts = [o["start"] for o in out["items"]]
    assert starts == sorted(starts, reverse=True) and starts[0] >= "2026-06"
    assert "No outage history from: olcf" in out["note"]


async def test_outages_upcoming_window(server):
    err, out = await call(server, "nersc_outages_search", when="upcoming", end="now+3days")
    assert not err, out
    assert [(o["facility"], o["systems"][0]) for o in out["items"]] == [("nersc", "archive"), ("olcf", "frontier")]
    err, msg = await call(server, "nersc_outages_search", start="last tuesday")
    assert err and "now-30days" in msg


async def test_systems_list_filters(server):
    err, out = await call(server, "nersc_systems_list", facility="nersc", type="filesystem")
    assert not err and out["total"] == 5
    err, out = await call(server, "nersc_systems_list", status="not_up")
    assert not err and all(s["status"] != "up" for s in out["items"])


async def test_raw_get_allowlist(server, upstream):
    err, out = await call(server, "nersc_api_get", facility="nersc", path="/status/notes")
    assert not err and out["data"] == [[]]
    for bad in ("/compute/jobs/perlmutter", "/status/../account", "/utilities/ls/perlmutter/x", "https://evil/"):
        err, msg = await call(server, "nersc_api_get", facility="nersc", path=bad)
        assert err and "not allowed" in msg, bad
    assert {c.request.method for c in upstream.calls} == {"GET"}


async def test_one_facility_down_others_answer(upstream):
    upstream.get(OLCF_URL + "/status").mock(return_value=httpx.Response(503, text="maintenance"))
    cfg = make_cfg()
    srv = create_server(cfg, build_facilities(cfg), now=lambda: NOW)
    err, out = await call(srv, "nersc_status_overview")
    assert not err
    assert "olcf" in out["unreachable"] and "HTTP 503" in out["unreachable"]["olcf"]
    assert {f["facility"] for f in out["facilities"]} == {"nersc", "esnet"}


async def test_cache_and_stale(upstream):
    t = [0.0]
    c = GetClient(NERSC_URL, re.compile(r"/status"), "NERSC", ttl=60, stale_max=600, timeout=5,
                  clock=lambda: t[0])
    route = upstream.get(NERSC_URL + "/status").mock(return_value=httpx.Response(200, json=[]))
    await c.get("/status")
    t[0] = 30
    assert (await c.get("/status")).age_s == 30 and route.call_count == 1
    t[0] = 120
    route.mock(return_value=httpx.Response(502))
    f = await c.get("/status")
    assert f.stale and route.call_count == 2
    t[0] = 1000
    with pytest.raises(UpstreamError):
        await c.get("/status")


def test_config_iri(monkeypatch):
    monkeypatch.setenv("NERSC_STATUS_IRI", "alcf=https://alcf.example/api/v1/")
    monkeypatch.setenv("NERSC_STATUS_FACILITIES", "nersc")
    cfg = Config.from_env()
    assert cfg.facilities == ("nersc",) and cfg.iri == {"alcf": "https://alcf.example/api/v1"}
    monkeypatch.setenv("NERSC_STATUS_IRI", "nersc=https://x")
    with pytest.raises(SystemExit):
        Config.from_env()


async def test_host_header_guard(upstream):
    from nersc_status_mcp.__main__ import build_http_app

    cfg = make_cfg(allowed_hosts=["mcp.example.org"])
    app = build_http_app(create_server(cfg, build_facilities(cfg)), cfg)
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://x") as h:
            body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
            hdrs = {"Accept": "application/json, text/event-stream"}
            bad = await h.post("/mcp", json=body, headers=hdrs | {"Host": "evil.example"})
            assert bad.status_code in (403, 421)


async def test_contradictory_times_flagged(server):
    err, out = await call(server, "nersc_outages_search", facility="nersc", system="thinlinc", when="past",
                          start="2026-12-04", end="2026-12-05", response_format="detailed")
    assert not err, out
    [o] = out["items"]
    assert o["note"] == "Facility data error: end time is before start time."
    assert "lasted" not in o["when"]


async def test_iri_facility(server):
    err, out = await call(server, "nersc_systems_list", facility="esnet", limit=3, response_format="detailed")
    assert not err, out
    assert out["total"] == 20 and out["items"][0]["name"] == "login" and out["items"][0]["status"] == "up"
    err, out = await call(server, "nersc_outages_search", facility="esnet", when="any", include_cancelled=True,
                          response_format="detailed")
    assert not err, out
    by = {o["title"]: o for o in out["items"]}
    # incident -> resource links resolve to names; the example's dangling id is kept as-is
    assert by["DTNs down"]["systems"] == ["dtns"] and by["DTNs down"]["state"] == "active"
    assert by["Startup"]["systems"][:2] == ["service_now", "global_common"]
    assert by["Gitlab update"]["state"] == "completed"


async def test_oversized_and_non_json_responses(upstream):
    from nersc_status_mcp import client as client_mod

    c = GetClient(NERSC_URL, re.compile(r"/status(/.*)?"), "NERSC", ttl=0, stale_max=0, timeout=5)
    upstream.get(NERSC_URL + "/status/big").mock(
        return_value=httpx.Response(200, content=b"[" + b"0," * (client_mod.MAX_BYTES // 2 + 10) + b"0]"))
    with pytest.raises(UpstreamError, match="more than"):
        await c.get("/status/big")
    upstream.get(NERSC_URL + "/status/html").mock(return_value=httpx.Response(200, text="<html>"))
    with pytest.raises(UpstreamError, match="non-JSON"):
        await c.get("/status/html")


def test_allowed_hosts_default_and_wildcard(monkeypatch):
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    assert Config.from_env().allowed_hosts == ["localhost", "127.0.0.1", "[::1]"]
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "*")
    assert Config.from_env().allowed_hosts == []


async def test_active_after_end_noted(server):
    err, out = await call(server, "nersc_outages_search", system="community_filesystem", when="past",
                          text="restripe", response_format="detailed")
    assert not err, out
    # The first restripe record was never closed; its follow-ups were.
    by_start = {o["start"]: o for o in out["items"]}
    assert "Still marked Active upstream" in by_start["2026-06-25T01:00:00Z"]["note"]
    assert "note" not in by_start["2026-07-07T01:00:00Z"]
    assert all(o["state"] == "completed" for o in out["items"])
