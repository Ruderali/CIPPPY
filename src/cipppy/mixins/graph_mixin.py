"""Microsoft Graph passthrough via CIPP (GET /api/ListGraphRequest)."""

import logging
from typing import Any, Dict, List, Optional, Sequence, Union

from ._params import join_values

logger = logging.getLogger(__name__)


class GraphMixin:
    """
    Run arbitrary Microsoft Graph GET requests against a managed tenant through CIPP.

    CIPP authenticates to the tenant with its own app, so no per-tenant Graph credentials
    are needed here. CIPP follows @odata.nextLink pages by default. Requires the
    CIPP.Core.Read role.

    For bulk/cross-tenant data, prefer the DB cache (DBCacheMixin). Use this for
    live data the cache doesn't hold, such as audit logs.
    """

    def graph_request(
        self,
        endpoint: str,
        tenant_filter: str,
        filter: Optional[str] = None,
        select: Optional[Union[str, Sequence[str]]] = None,
        expand: Optional[str] = None,
        orderby: Optional[str] = None,
        top: Optional[int] = None,
        no_pagination: bool = False,
        version: Optional[str] = None,
        count: Optional[bool] = None,
    ) -> List[Dict[str, Any]]:
        """
        GET a Graph collection for one tenant.

        Args:
            endpoint: Graph path without version, e.g. 'auditLogs/directoryAudits'
            tenant_filter: Tenant default domain
            filter: OData $filter
            select: Fields for $select (list or comma string)
            expand: OData $expand
            orderby: OData $orderby, e.g. 'activityDateTime asc'
            top: Graph PAGE SIZE (not a result limit unless no_pagination=True)
            no_pagination: Return only the first page
            version: 'v1.0' or 'beta' (CIPP defaults to beta)
            count: Send $count=true (needed by some advanced queries)

        Returns:
            list: Records (dicts)

        Raises:
            ForbiddenError: If the API client lacks CIPP.Core.Read
            APIError: If CIPP or Graph rejects the request

        Example:
            events = cipp.graph_request(
                "auditLogs/directoryAudits",
                "contoso.onmicrosoft.com",
                filter="activityDisplayName eq 'Add member to group'",
            )
        """
        params: Dict[str, Any] = {"Endpoint": endpoint, "tenantFilter": tenant_filter}
        if filter:
            params["$filter"] = filter
        fields = join_values(select)
        if fields:
            params["$select"] = fields
        if expand:
            params["$expand"] = expand
        if orderby:
            params["$orderby"] = orderby
        if top:
            params["$top"] = int(top)
        if no_pagination:
            params["NoPagination"] = "true"
        if version:
            params["Version"] = version
        if count is not None:
            params["$count"] = "true" if count else "false"
        logger.debug(f"Graph request {endpoint} for {tenant_filter}")
        rows = [
            r
            for r in self._unwrap(self.get("ListGraphRequest", params=params))
            if isinstance(r, dict)
        ]
        logger.info(f"Graph {endpoint} for {tenant_filter}: {len(rows)} records")
        return rows
