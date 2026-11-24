"""Factories for building realistic CIPP API response data."""

import json
from typing import List, Optional

TEST_ID = "CustomScript-9a8b7c6d-0000-4000-8000-123456789abc"


def make_tenant_data(
    customer_id: str = "aaaaaaaa-0000-0000-0000-000000000001",
    default_domain: str = "contoso.onmicrosoft.com",
    display_name: str = "Contoso",
    **overrides,
) -> dict:
    """Build a dict matching one row of GET /api/ListTenants."""
    data = {
        "customerId": customer_id,
        "defaultDomainName": default_domain,
        "displayName": display_name,
        "initialDomainName": default_domain,
        "delegatedPrivilegeStatus": "granularDelegatedAdminPrivileges",
        "domains": [default_domain, default_domain.replace(".onmicrosoft.com", ".com")],
        "Excluded": False,
        "GraphErrorCount": 0,
        "LastGraphError": None,
        "RequiresRefresh": False,
        "SomeFieldWeDontModel": "ignored",
    }
    data.update(overrides)
    return data


def make_result_item(severity: str = "High", item: str = "Example check", **overrides) -> dict:
    """Build one generic item of a custom test's ResultDataJson."""
    data = {"Severity": severity, "Item": item, "Detail": "Something to look at"}
    data.update(overrides)
    return data


def make_test_result_data(
    tenant: str = "contoso.onmicrosoft.com",
    tenant_name: str = "Contoso",
    test_id: str = TEST_ID,
    status: str = "Failed",
    findings: Optional[List[dict]] = None,
    summary_only: bool = False,
    **overrides,
) -> dict:
    """Build a dict matching one row of GET /api/ListTestResultsTenants."""
    if findings is None:
        findings = [make_result_item()]
    data = {
        "PartitionKey": tenant,
        "RowKey": test_id,
        "Timestamp": "2026-11-23T02:00:00.1234567Z",
        "Status": status,
        "Risk": "High",
        "Name": "Example Custom Test",
        "Pillar": "",
        "UserImpact": "Low",
        "ImplementationEffort": "Low",
        "Category": "Custom",
        "TestType": "Custom",
        "Tenant": tenant,
        "TenantId": "aaaaaaaa-0000-0000-0000-000000000001",
        "TenantName": tenant_name,
        "Suite": "Custom",
        "LastRun": "2026-11-23T02:00:00.1234567Z",
        "Description": "An example custom test",
        "ReturnType": "JSON",
        "Enabled": True,
    }
    if not summary_only:
        data["ResultMarkdown"] = "| Severity | Policy |\n|---|---|"
        data["ResultDataJson"] = json.dumps(findings)
        data["MarkdownTemplate"] = ""
    data.update(overrides)
    return data


def wrap_results(rows: list, counts: Optional[dict] = None) -> dict:
    """Wrap rows the way current CIPP does: {"Results": [...]} (+ Counts)."""
    body = {"Results": rows}
    if counts is not None:
        body["Counts"] = counts
    return body
