"""Tests for TenantMixin methods."""

import pytest
import responses

from cipppy.exceptions import NotFoundError
from cipppy.models.tenant import Tenant
from tests.conftest import API
from tests.factories import make_tenant_data, wrap_results

TENANTS = [
    make_tenant_data(),
    make_tenant_data(
        customer_id="aaaaaaaa-0000-0000-0000-000000000002",
        default_domain="fabrikam.onmicrosoft.com",
        display_name="Fabrikam Holdings",
    ),
    make_tenant_data(
        customer_id="aaaaaaaa-0000-0000-0000-000000000003",
        default_domain="fab.onmicrosoft.com",
        display_name="Fab",
    ),
]


def _tenant_calls(rsps):
    return [c for c in rsps.calls if "ListTenants" in c.request.url]


class TestTenantCache:
    def test_init_creates_attribute(self, client):
        assert not hasattr(client, "_tenant_cache")
        client._init_tenant_cache()
        assert hasattr(client, "_tenant_cache")

    def test_set_ttl(self, client):
        client._init_tenant_cache()
        client.set_tenant_cache_ttl(60)
        assert client._tenant_cache_ttl == 60
        assert client._tenant_cache.ttl == 60

    def test_set_ttl_before_init_is_respected(self, client):
        client.set_tenant_cache_ttl(42)
        client._init_tenant_cache()
        assert client._tenant_cache.ttl == 42

    def test_clear_when_not_initialized(self, client):
        client.clear_tenant_cache()

    def test_cache_hit_one_api_call(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/ListTenants", json=TENANTS)
        client.get_tenants()
        client.get_tenants()
        assert len(_tenant_calls(activate_responses)) == 1

    def test_no_cache_always_fetches(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/ListTenants", json=TENANTS)
        client.get_tenants(use_cache=False)
        client.get_tenants(use_cache=False)
        assert len(_tenant_calls(activate_responses)) == 2

    def test_clear_forces_refetch(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/ListTenants", json=TENANTS)
        client.get_tenants()
        client.clear_tenant_cache()
        client.get_tenants()
        assert len(_tenant_calls(activate_responses)) == 2


class TestGetTenants:
    def test_returns_models_with_client(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/ListTenants", json=TENANTS)
        tenants = client.get_tenants()
        assert len(tenants) == 3
        assert all(isinstance(t, Tenant) for t in tenants)
        assert tenants[0]._client is client

    def test_handles_wrapped_response(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/ListTenants", json=wrap_results(TENANTS))
        assert len(client.get_tenants()) == 3

    def test_skips_all_tenants_pseudo_row(self, activate_responses, client):
        pseudo = make_tenant_data(
            customer_id="AllTenants", default_domain="AllTenants", display_name="*All Tenants"
        )
        activate_responses.add(responses.GET, f"{API}/ListTenants", json=[pseudo] + TENANTS)
        assert len(client.get_tenants()) == 3


class TestGetTenant:
    @pytest.fixture(autouse=True)
    def _mock(self, activate_responses):
        activate_responses.add(responses.GET, f"{API}/ListTenants", json=TENANTS)

    def test_requires_a_key(self, client):
        with pytest.raises(ValueError):
            client.get_tenant()

    def test_by_id_case_insensitive(self, client):
        t = client.get_tenant(tenant_id="AAAAAAAA-0000-0000-0000-000000000002")
        assert t.displayName == "Fabrikam Holdings"

    def test_by_default_domain(self, client):
        assert client.get_tenant(domain="Fab.onmicrosoft.com").displayName == "Fab"

    def test_by_secondary_domain(self, client):
        assert client.get_tenant(domain="contoso.com").displayName == "Contoso"

    def test_name_exact_beats_partial(self, client):
        # "fab" partially matches "Fabrikam Holdings" (listed first) but exactly matches "Fab"
        assert client.get_tenant(name="fab").defaultDomainName == "fab.onmicrosoft.com"

    def test_name_partial(self, client):
        assert client.get_tenant(name="holdings").displayName == "Fabrikam Holdings"

    @pytest.mark.parametrize(
        "kwargs", [{"tenant_id": "nope"}, {"domain": "nope.com"}, {"name": "nope"}]
    )
    def test_not_found(self, client, kwargs):
        with pytest.raises(NotFoundError):
            client.get_tenant(**kwargs)
