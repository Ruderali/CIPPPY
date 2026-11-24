"""Tests for DBCacheMixin methods."""

from urllib.parse import parse_qs, urlparse

import responses

from tests.conftest import API

URL = f"{API}/ListDBCache"


def _query(rsps):
    call = [c for c in rsps.calls if "ListDBCache" in c.request.url][-1]
    return {k: v[0] for k, v in parse_qs(urlparse(call.request.url).query).items()}


def test_types(activate_responses, client):
    activate_responses.add(responses.GET, URL, json={"Results": ["Groups", "Users"]})
    assert client.get_db_cache_types("contoso.onmicrosoft.com") == ["Groups", "Users"]
    assert _query(activate_responses) == {
        "tenantFilter": "contoso.onmicrosoft.com",
        "type": "_availableTypes",
    }


def test_counts(activate_responses, client):
    row = {"Tenant": "c.com", "Type": "Users", "Count": 5, "LastRefresh": "2026-11-20T19:30:59Z"}
    activate_responses.add(responses.GET, URL, json={"Results": [row, "junk"]})
    assert client.get_db_cache_counts(cache_type="Users") == [row]
    assert _query(activate_responses) == {
        "tenantFilter": "AllTenants",
        "countsOnly": "true",
        "type": "Users",
    }


def test_records_with_select_and_top(activate_responses, client):
    activate_responses.add(
        responses.GET, URL, json={"Results": [{"id": "1", "Tenant": "a.com"}, {"id": "2"}]}
    )
    rows = client.get_db_cache("Users", select=["id", "userPrincipalName"], top=10)
    assert len(rows) == 2
    assert _query(activate_responses) == {
        "tenantFilter": "AllTenants",
        "type": "Users",
        "select": "id,userPrincipalName",
        "top": "10",
    }


def test_single_tenant_stamps_missing_tenant(activate_responses, client):
    activate_responses.add(responses.GET, URL, json=[{"id": "1"}, {"id": "2", "Tenant": "x.com"}])
    rows = client.get_db_cache("Users", tenant_filter="c.com", select="id")
    assert [r["Tenant"] for r in rows] == ["c.com", "x.com"]
    assert _query(activate_responses)["select"] == "id"


def test_by_tenant(activate_responses, client):
    activate_responses.add(
        responses.GET,
        URL,
        json={
            "Results": [
                {"id": "1", "Tenant": "a.com"},
                {"id": "2", "Tenant": "b.com"},
                {"id": "3", "Tenant": "a.com"},
            ]
        },
    )
    grouped = client.get_db_cache_by_tenant("Groups")
    assert {k: [r["id"] for r in v] for k, v in grouped.items()} == {
        "a.com": ["1", "3"],
        "b.com": ["2"],
    }
