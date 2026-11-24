"""Tests for TestResultMixin methods."""

from urllib.parse import parse_qs, urlparse

import responses

from cipppy.models.test_result import TestResult
from tests.conftest import API
from tests.factories import (
    TEST_ID,
    make_test_result_data,
    wrap_results,
)

URL = f"{API}/ListTestResultsTenants"


def _query(rsps):
    call = [c for c in rsps.calls if "ListTestResultsTenants" in c.request.url][-1]
    return {k: v[0] for k, v in parse_qs(urlparse(call.request.url).query).items()}


class TestParams:
    def test_minimal(self, activate_responses, client):
        activate_responses.add(responses.GET, URL, json=wrap_results([]))
        client.get_test_results(TEST_ID)
        assert _query(activate_responses) == {"testId": TEST_ID}

    def test_all_options_and_list_joining(self, activate_responses, client):
        activate_responses.add(responses.GET, URL, json=wrap_results([]))
        client.get_test_results(
            [TEST_ID, "OtherTest"],
            tenant_filter=["a.onmicrosoft.com", "b.onmicrosoft.com"],
            status=["Failed", "Investigate"],
            summary_only=True,
            test_type="Custom",
            risk="High",
            category="Custom",
            row_status="Failed",
        )
        assert _query(activate_responses) == {
            "testId": f"{TEST_ID},OtherTest",
            "tenantFilter": "a.onmicrosoft.com,b.onmicrosoft.com",
            "status": "Failed,Investigate",
            "summaryOnly": "true",
            "testType": "Custom",
            "risk": "High",
            "category": "Custom",
            "rowStatus": "Failed",
        }

    def test_empty_list_omitted(self, activate_responses, client):
        activate_responses.add(responses.GET, URL, json=wrap_results([]))
        client.get_test_results(TEST_ID, tenant_filter=[])
        assert "tenantFilter" not in _query(activate_responses)


class TestGetTestResults:
    def test_wrapped_response(self, activate_responses, client):
        rows = [make_test_result_data(), make_test_result_data(tenant="fabrikam.onmicrosoft.com")]
        activate_responses.add(responses.GET, URL, json=wrap_results(rows))
        results = client.get_test_results(TEST_ID)
        assert len(results) == 2
        assert all(isinstance(r, TestResult) for r in results)
        assert results[0]._client is client

    def test_bare_array_response(self, activate_responses, client):
        activate_responses.add(responses.GET, URL, json=[make_test_result_data()])
        assert len(client.get_test_results(TEST_ID)) == 1

    def test_empty_array(self, activate_responses, client):
        activate_responses.add(responses.GET, URL, json=[])
        assert client.get_test_results(TEST_ID) == []


class TestCounts:
    def test_counts_only(self, activate_responses, client):
        counts = {"TotalResults": 3, "Failed": 2, "TenantsFailing": 2}
        activate_responses.add(responses.GET, URL, json=wrap_results([], counts=counts))
        assert client.get_test_result_counts(TEST_ID) == counts
        assert _query(activate_responses)["countsOnly"] == "true"

    def test_counts_missing(self, activate_responses, client):
        activate_responses.add(responses.GET, URL, json=[])
        assert client.get_test_result_counts(TEST_ID) == {}
