"""CIPP reporting database (nightly cache) read methods."""

import logging
from collections import defaultdict
from typing import Any, Dict, List, Optional, Sequence, Union

from ._params import join_values

logger = logging.getLogger(__name__)

ALL_TENANTS = "AllTenants"


class DBCacheMixin:
    """
    Read CIPP's reporting database (CippReportingDB) via GET /api/ListDBCache.

    CIPP's background jobs refresh this cache nightly, and it's the same data CIPP's own
    tests read through Get-CIPPTestData. Reading it makes no live Graph calls and is
    fast across many tenants. Requires the CIPP.Core.Read role.

    Records are returned as plain dicts (raw Graph-shaped objects), each stamped with
    the owning tenant's default domain under the "Tenant" key.
    """

    # ========================================================================
    # DISCOVERY / FRESHNESS
    # ========================================================================

    def get_db_cache_types(self, tenant_filter: str) -> List[str]:
        """
        List the cache collections available for a tenant.

        Args:
            tenant_filter: Tenant default domain (or 'AllTenants')

        Returns:
            list: Collection names, e.g. ['ConditionalAccessPolicies', 'Groups', 'Users', ...]

        Example:
            types = cipp.get_db_cache_types("contoso.onmicrosoft.com")
        """
        data = self.get(
            "ListDBCache", params={"tenantFilter": tenant_filter, "type": "_availableTypes"}
        )
        return [str(t) for t in self._unwrap(data)]

    def get_db_cache_counts(
        self,
        tenant_filter: str = ALL_TENANTS,
        cache_type: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """
        Get per-tenant, per-collection record counts and last-refresh times.

        Cheap: reads pre-computed count rows, never the records themselves.

        Args:
            tenant_filter: Tenant default domain, or 'AllTenants' (default)
            cache_type: Restrict to one collection

        Returns:
            list: Dicts with Tenant, Type, Count, LastRefresh, Scheduled

        Example:
            for row in cipp.get_db_cache_counts(cache_type="Users"):
                print(row["Tenant"], row["Count"], row["LastRefresh"])
        """
        params: Dict[str, Any] = {"tenantFilter": tenant_filter, "countsOnly": "true"}
        if cache_type:
            params["type"] = cache_type
        return [
            r for r in self._unwrap(self.get("ListDBCache", params=params)) if isinstance(r, dict)
        ]

    # ========================================================================
    # RECORDS
    # ========================================================================

    def get_db_cache(
        self,
        cache_type: str,
        tenant_filter: str = ALL_TENANTS,
        select: Optional[Union[str, Sequence[str]]] = None,
        top: Optional[int] = None,
    ) -> List[Dict[str, Any]]:
        """
        Get cached records of one collection for one tenant or all tenants.

        Args:
            cache_type: Collection name, e.g. 'Users', 'Groups', 'ConditionalAccessPolicies'
            tenant_filter: Tenant default domain, or 'AllTenants' (default)
            select: Top-level fields to keep (a kept field keeps its whole subtree).
                Shrinks the response a lot for wide collections like Users.
            top: Cap on records (a GLOBAL cap for AllTenants; use for sampling, not paging)

        Returns:
            list: Raw record dicts, each with a "Tenant" key

        Raises:
            ForbiddenError: If the API client lacks CIPP.Core.Read
            APIError: If the API request fails

        Example:
            users = cipp.get_db_cache("Users", select=["id", "userPrincipalName", "accountEnabled"])
        """
        params: Dict[str, Any] = {"tenantFilter": tenant_filter, "type": cache_type}
        fields = join_values(select)
        if fields:
            params["select"] = fields
        if top:
            params["top"] = int(top)
        logger.debug(f"Fetching DB cache {cache_type} for {tenant_filter}")
        rows = [
            r for r in self._unwrap(self.get("ListDBCache", params=params)) if isinstance(r, dict)
        ]
        if tenant_filter != ALL_TENANTS:
            for r in rows:
                r.setdefault("Tenant", tenant_filter)
        logger.info(f"Fetched {len(rows)} cached {cache_type} records for {tenant_filter}")
        return rows

    def get_db_cache_by_tenant(
        self,
        cache_type: str,
        tenant_filter: str = ALL_TENANTS,
        select: Optional[Union[str, Sequence[str]]] = None,
    ) -> Dict[str, List[Dict[str, Any]]]:
        """
        Same as get_db_cache(), grouped into {tenant_domain: [records]}.

        Example:
            groups = cipp.get_db_cache_by_tenant("Groups", select="id,displayName,members")
        """
        grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        for r in self.get_db_cache(cache_type, tenant_filter=tenant_filter, select=select):
            grouped[str(r.get("Tenant", ""))].append(r)
        return dict(grouped)
