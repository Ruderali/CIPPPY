"""Tests for DomainMixin."""

from urllib.parse import parse_qs, urlparse

import pytest
import responses

from cipppy.exceptions import APIError
from tests.conftest import API


def _query(rsps, endpoint):
    call = [c for c in rsps.calls if endpoint in c.request.url][-1]
    return {k: v[0] for k, v in parse_qs(urlparse(call.request.url).query).items()}


def test_domain_analyser_all_tenants(activate_responses, client):
    rows = [{"Domain": "contoso.com", "Tenant": "contoso.com", "DMARCActionPolicy": "Reject"}]
    activate_responses.add(responses.GET, f"{API}/ListDomainAnalyser", json=rows)
    assert client.get_domain_analyser() == rows
    assert _query(activate_responses, "ListDomainAnalyser") == {"tenantFilter": "AllTenants"}


def test_domain_analyser_one_tenant_wrapped(activate_responses, client):
    activate_responses.add(
        responses.GET, f"{API}/ListDomainAnalyser", json={"Results": [{"Domain": "a.com"}, "junk"]}
    )
    assert client.get_domain_analyser("a.com") == [{"Domain": "a.com"}]


@pytest.mark.parametrize(
    "method,action",
    [
        ("read_spf_record", "ReadSpfRecord"),
        ("read_dkim_record", "ReadDkimRecord"),
        ("read_dmarc_policy", "ReadDmarcPolicy"),
    ],
)
def test_live_checks_send_action_and_domain_only(activate_responses, client, method, action):
    activate_responses.add(
        responses.GET, f"{API}/ListDomainHealth", json={"Domain": "a.com", "Record": "x"}
    )
    assert getattr(client, method)("a.com") == {"Domain": "a.com", "Record": "x"}
    # never a Selector parameter: CIPP persists selectors when one is sent (write side effect)
    assert _query(activate_responses, "ListDomainHealth") == {"Action": action, "Domain": "a.com"}


def test_unexpected_health_response(activate_responses, client):
    activate_responses.add(responses.GET, f"{API}/ListDomainHealth", json=[])
    with pytest.raises(APIError):
        client.read_spf_record("a.com")
