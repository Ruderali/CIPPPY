"""Microsoft Graph passthrough via CIPP (GET /api/ListGraphRequest)."""

import logging
import re
import time
from typing import Any, Dict, List, Optional, Sequence, Union

from ..exceptions import APIError, GraphError, GraphThrottledError
from ._params import join_values

logger = logging.getLogger(__name__)

# CIPP's ListGraphRequest wraps every Graph failure as HTTP 400 with this body
_GRAPH_ERROR = re.compile(
    r"Graph Error:\s*(?P<msg>.*?)(?:\s+-\s+Endpoint:\s*(?P<ep>.*))?\s*$", re.S
)
# CIPP sometimes prefixes its own script location: "Exception at C:\...\X.ps1:189 - <graph msg>"
_CIPP_LOCATION = re.compile(r"^Exception at \S+?\.ps1:\d+\s+-\s+", re.I)
# Graph's own throttling wording varies by workload. CIPP drops the 429, so text is all we have.
_THROTTLED = re.compile(
    r"too\s*many\s*requests|toomanyrequests|rate\s*limit|throttl|server\s*busy|"
    r"temporarily\s*unavailable",
    re.I,
)


def _error_text(body: Any) -> str:
    if isinstance(body, str):
        return body
    if isinstance(body, dict):
        for key in ("Results", "Error", "error", "message"):
            value = body.get(key)
            if isinstance(value, str):
                return value
    return ""


def as_graph_error(err: APIError) -> Optional[GraphError]:
    """Turn CIPP's 400 "Graph Error: ..." into GraphError / GraphThrottledError, else None."""
    if err.status_code != 400:
        return None
    m = _GRAPH_ERROR.search(_error_text(err.response))
    if not m:
        return None
    msg = _CIPP_LOCATION.sub("", m.group("msg").strip())
    endpoint = (m.group("ep") or "").strip()
    cls = GraphThrottledError if _THROTTLED.search(msg) else GraphError
    return cls(
        f"Graph error for {endpoint or 'Graph request'}: {msg}",
        graph_message=msg,
        endpoint=endpoint,
        status_code=400,
        response=err.response,
    )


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
            GraphThrottledError: Graph throttling CIPP couldn't get past (after graph_retries)
            GraphError: Graph rejected the request (licensing, permissions, bad query, ...)
            ForbiddenError: If the API client lacks CIPP.Core.Read
            APIError: If CIPP itself fails (after the client's normal retries)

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
        rows = [r for r in self._unwrap(self._graph_get(params)) if isinstance(r, dict)]
        logger.info(f"Graph {endpoint} for {tenant_filter}: {len(rows)} records")
        return rows

    def _graph_get(self, params: Dict[str, Any]) -> Any:
        """GET ListGraphRequest; map CIPP's wrapped Graph errors, optionally retry throttling."""
        retries = int(getattr(self, "graph_retries", 0) or 0)
        attempt = 0
        while True:
            try:
                return self.get("ListGraphRequest", params=params)
            except GraphError:
                raise
            except APIError as e:
                graph_err = as_graph_error(e)
                if graph_err is None:
                    raise
                if isinstance(graph_err, GraphThrottledError) and attempt < retries:
                    wait = self._backoff(attempt) if hasattr(self, "_backoff") else 0
                    logger.warning(
                        f"Graph throttled for {graph_err.endpoint} via CIPP, retrying in "
                        f"{wait:.1f}s (graph attempt {attempt + 1}/{retries})"
                    )
                    time.sleep(wait)
                    attempt += 1
                    continue
                raise graph_err from e
