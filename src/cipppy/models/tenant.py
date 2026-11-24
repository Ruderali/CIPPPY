from dataclasses import dataclass, field
from typing import Any, List, Optional

# Fields returned by GET /api/ListTenants that we care about. Unknown fields are dropped.
_TENANT_KNOWN_FIELDS = {
    "customerId",
    "defaultDomainName",
    "displayName",
    "initialDomainName",
    "delegatedPrivilegeStatus",
    "domains",
    "Excluded",
    "GraphErrorCount",
    "LastGraphError",
    "RequiresRefresh",
}


@dataclass
class Tenant:
    """A managed tenant as returned by CIPP's ListTenants.

    customerId is the Entra tenant ID (GUID); defaultDomainName is what CIPP uses as
    tenantFilter and as the PartitionKey on most of its tables.
    """

    customerId: str
    defaultDomainName: str
    displayName: str = ""
    initialDomainName: str = ""
    delegatedPrivilegeStatus: str = ""
    domains: List[str] = field(default_factory=list)
    Excluded: bool = False
    GraphErrorCount: int = 0
    LastGraphError: Optional[str] = None
    RequiresRefresh: bool = False
    _client: Optional[Any] = field(default=None, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict, client: Optional[Any] = None) -> "Tenant":
        """Create a Tenant from an API response dict, ignoring unknown fields."""
        filtered = {k: v for k, v in data.items() if k in _TENANT_KNOWN_FIELDS}
        filtered.setdefault("customerId", "")
        filtered.setdefault("defaultDomainName", "")
        if filtered.get("displayName") is None:
            filtered["displayName"] = filtered["defaultDomainName"]
        domains = filtered.get("domains")
        if isinstance(domains, str):
            filtered["domains"] = [d.strip() for d in domains.split(",") if d.strip()]
        elif domains is None:
            filtered["domains"] = []
        for flag in ("Excluded", "RequiresRefresh"):
            if flag in filtered:
                filtered[flag] = bool(filtered[flag])
        if "GraphErrorCount" in filtered:
            try:
                filtered["GraphErrorCount"] = int(filtered["GraphErrorCount"] or 0)
            except (TypeError, ValueError):
                filtered["GraphErrorCount"] = 0
        filtered["_client"] = client
        return cls(**filtered)

    @property
    def tenant_filter(self) -> str:
        """The value to pass as tenantFilter for this tenant."""
        return self.defaultDomainName

    def get_test_results(self, test_id: str, **kwargs) -> list:
        """
        Convenience: fetch test results for just this tenant.

        Raises:
            RuntimeError: If the tenant was not created with a client reference
        """
        if not self._client:
            raise RuntimeError(
                "Tenant not initialized with client reference. "
                "Use cipp.get_tenants() or pass client= to Tenant.from_dict()"
            )
        return self._client.get_test_results(test_id, tenant_filter=self.tenant_filter, **kwargs)
