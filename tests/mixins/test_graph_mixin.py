"""Tests for GraphMixin."""

from urllib.parse import parse_qs, urlparse

import responses

from tests.conftest import API

URL = f"{API}/ListGraphRequest"


def _query(rsps):
    call = [c for c in rsps.calls if "ListGraphRequest" in c.request.url][-1]
    return {k: v[0] for k, v in parse_qs(urlparse(call.request.url).query).items()}


def test_minimal(activate_responses, client):
    activate_responses.add(responses.GET, URL, json={"Results": [{"id": "1"}, "junk"]})
    assert client.graph_request("users", "c.com") == [{"id": "1"}]
    assert _query(activate_responses) == {"Endpoint": "users", "tenantFilter": "c.com"}


def test_all_options(activate_responses, client):
    activate_responses.add(responses.GET, URL, json=[])
    client.graph_request(
        "auditLogs/directoryAudits",
        "c.com",
        filter="activityDisplayName eq 'x'",
        select=["id", "activityDateTime"],
        expand="members",
        orderby="activityDateTime asc",
        top=5,
        no_pagination=True,
        version="v1.0",
        count=True,
    )
    assert _query(activate_responses) == {
        "Endpoint": "auditLogs/directoryAudits",
        "tenantFilter": "c.com",
        "$filter": "activityDisplayName eq 'x'",
        "$select": "id,activityDateTime",
        "$expand": "members",
        "$orderby": "activityDateTime asc",
        "$top": "5",
        "NoPagination": "true",
        "Version": "v1.0",
        "$count": "true",
    }
