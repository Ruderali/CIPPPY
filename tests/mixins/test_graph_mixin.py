"""Tests for GraphMixin."""

from urllib.parse import parse_qs, urlparse

import pytest
import responses

from cipppy.exceptions import APIError, GraphError, GraphThrottledError, RateLimitError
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


# ---- CIPP's wrapped Graph errors ----------------------------------------------------------

# Body shape from CIPP's Invoke-ListGraphRequest catch block (HTTP 400, plain string)
PERMISSION = (
    "Graph Error: We do not have permissions to access this resource, try performing a CPV "
    "refresh in Application Settings -> Permissions or Try with AsApp: true - Endpoint: users"
)
THROTTLED = (
    "Graph Error: Too many requests. Please try again later. - Endpoint: auditLogs/directoryAudits"
)


def test_graph_error_mapped_with_message_and_endpoint(activate_responses, client):
    activate_responses.add(responses.GET, URL, json=PERMISSION, status=400)
    with pytest.raises(GraphError) as exc:
        client.graph_request("users", "c.com")
    e = exc.value
    assert not isinstance(e, GraphThrottledError)
    assert e.endpoint == "users" and e.graph_message.startswith("We do not have permissions")
    assert "-> Permissions" in e.graph_message  # inner " - " text doesn't confuse the parse
    assert isinstance(e, APIError) and e.status_code == 400


def test_throttling_text_becomes_rate_limit_error(activate_responses, client):
    activate_responses.add(responses.GET, URL, json=THROTTLED, status=400)
    with pytest.raises(GraphThrottledError) as exc:
        client.graph_request("auditLogs/directoryAudits", "c.com")
    assert (
        isinstance(exc.value, RateLimitError) and exc.value.endpoint == "auditLogs/directoryAudits"
    )
    calls = [c for c in activate_responses.calls if "ListGraphRequest" in c.request.url]
    assert len(calls) == 1  # graph_retries defaults to 0: CIPP already retried


def test_graph_retries_opt_in(activate_responses, client, monkeypatch):
    monkeypatch.setattr("cipppy.mixins.graph_mixin.time.sleep", lambda s: None)
    client.graph_retries = 2
    activate_responses.add(responses.GET, URL, json=THROTTLED, status=400)
    activate_responses.add(responses.GET, URL, json={"Results": [{"id": "1"}]}, status=200)
    assert client.graph_request("auditLogs/directoryAudits", "c.com") == [{"id": "1"}]


def test_graph_retries_never_retry_genuine_graph_errors(activate_responses, client):
    client.graph_retries = 3
    activate_responses.add(responses.GET, URL, json=PERMISSION, status=400)
    with pytest.raises(GraphError):
        client.graph_request("users", "c.com")
    assert len([c for c in activate_responses.calls if "ListGraphRequest" in c.request.url]) == 1


def test_other_400s_stay_plain_api_errors(activate_responses, client):
    activate_responses.add(responses.GET, URL, json={"Error": "bad tenant"}, status=400)
    with pytest.raises(APIError) as exc:
        client.graph_request("users", "c.com")
    assert type(exc.value) is APIError


def test_cipp_script_location_prefix_stripped(activate_responses, client):
    # real shape seen from CIPP for a bad $filter
    body = (
        "Graph Error: Exception at C:\\home\\site\\wwwroot\\Modules\\CIPPCore\\Public\\GraphHelper"
        "\\New-GraphGetRequest.ps1:189 - Property 'thisIsNot' not found on type user"
        " - Endpoint: users"
    )
    activate_responses.add(responses.GET, URL, json=body, status=400)
    with pytest.raises(GraphError) as exc:
        client.graph_request("users", "c.com")
    assert exc.value.graph_message == "Property 'thisIsNot' not found on type user"
    assert exc.value.endpoint == "users"
