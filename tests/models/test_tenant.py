"""Tests for the Tenant model."""

from unittest.mock import MagicMock

import pytest

from cipppy.models.tenant import Tenant
from tests.factories import make_tenant_data


def test_from_dict_drops_unknown_fields():
    t = Tenant.from_dict(make_tenant_data())
    assert t.defaultDomainName == "contoso.onmicrosoft.com"
    assert not hasattr(t, "SomeFieldWeDontModel")


def test_domains_as_comma_string():
    t = Tenant.from_dict(make_tenant_data(domains="a.com, b.com"))
    assert t.domains == ["a.com", "b.com"]


def test_null_display_name_falls_back_to_domain():
    t = Tenant.from_dict(make_tenant_data(displayName=None))
    assert t.displayName == "contoso.onmicrosoft.com"


def test_graph_error_count_bad_value():
    assert Tenant.from_dict(make_tenant_data(GraphErrorCount="x")).GraphErrorCount == 0


def test_minimal_dict():
    t = Tenant.from_dict({})
    assert t.customerId == "" and t.domains == []


def test_tenant_filter():
    assert Tenant.from_dict(make_tenant_data()).tenant_filter == "contoso.onmicrosoft.com"


def test_get_test_results_delegates_to_client():
    client = MagicMock()
    t = Tenant.from_dict(make_tenant_data(), client=client)
    t.get_test_results("CustomScript-x", status="Failed")
    client.get_test_results.assert_called_once_with(
        "CustomScript-x", tenant_filter="contoso.onmicrosoft.com", status="Failed"
    )


def test_get_test_results_without_client_raises():
    with pytest.raises(RuntimeError):
        Tenant.from_dict(make_tenant_data()).get_test_results("x")
