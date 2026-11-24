"""Stored CIPP test results (built-in and custom tests) across tenants."""

import logging
from typing import Any, Dict, List, Optional

from ..models.test_result import TestResult
from ._params import StrOrList
from ._params import join_values as _join

logger = logging.getLogger(__name__)


class TestResultMixin:
    """Stored CIPP test results (built-in and custom tests) across tenants."""

    __test__ = False  # stop pytest trying to collect this as a test class

    # ========================================================================
    # QUERY BUILDING
    # ========================================================================

    @staticmethod
    def _build_test_result_params(
        test_id: Optional[StrOrList] = None,
        tenant_filter: Optional[StrOrList] = None,
        status: Optional[StrOrList] = None,
        test_type: Optional[str] = None,
        risk: Optional[str] = None,
        category: Optional[str] = None,
        summary_only: bool = False,
        row_status: Optional[StrOrList] = None,
        counts_only: bool = False,
    ) -> Dict[str, Any]:
        params: Dict[str, Any] = {
            "testId": _join(test_id),
            "tenantFilter": _join(tenant_filter),
            "status": _join(status),
            "rowStatus": _join(row_status),
            "testType": test_type,
            "risk": risk,
            "category": category,
        }
        if summary_only:
            params["summaryOnly"] = "true"
        if counts_only:
            params["countsOnly"] = "true"
        return {k: v for k, v in params.items() if v is not None}

    # ========================================================================
    # CORE METHODS
    # ========================================================================

    def get_test_results(
        self,
        test_id: Optional[StrOrList] = None,
        tenant_filter: Optional[StrOrList] = None,
        status: Optional[StrOrList] = None,
        summary_only: bool = False,
        test_type: Optional[str] = None,
        risk: Optional[str] = None,
        category: Optional[str] = None,
        row_status: Optional[StrOrList] = None,
    ) -> List[TestResult]:
        """
        Get stored test results across one, many or all tenants.

        Wraps GET /api/ListTestResultsTenants (role: Tenant.Reports.Read).

        Args:
            test_id: One or more test IDs (RowKey), e.g. 'CustomScript-<guid>'
            tenant_filter: One or more tenant domains. Omit for all tenants.
            status: Filter the scan to these statuses (Passed, Failed, Investigate, ...)
            summary_only: Drop ResultMarkdown/ResultDataJson server-side for a lighter read
            test_type: Identity, Devices or Custom
            risk: High, Medium or Low
            category: Test category name
            row_status: Return rows only for these statuses (scan/counts still cover all)

        Returns:
            list: List of TestResult objects

        Raises:
            ForbiddenError: If the API client lacks Tenant.Reports.Read or IP not allowed
            APIError: If the API request fails

        Example:
            results = cipp.get_test_results("CustomScript-1234", status="Failed")
            for r in results:
                print(r.TenantName, r.Status, r.LastRun)
        """
        params = self._build_test_result_params(
            test_id=test_id,
            tenant_filter=tenant_filter,
            status=status,
            test_type=test_type,
            risk=risk,
            category=category,
            summary_only=summary_only,
            row_status=row_status,
        )
        logger.debug(f"Fetching test results with params {params}")
        rows = self._unwrap(self.get("ListTestResultsTenants", params=params))
        results = [TestResult.from_dict(r, client=self) for r in rows if isinstance(r, dict)]
        logger.info(f"Fetched {len(results)} test results")
        return results

    def get_test_result_counts(
        self,
        test_id: Optional[StrOrList] = None,
        tenant_filter: Optional[StrOrList] = None,
        status: Optional[StrOrList] = None,
        test_type: Optional[str] = None,
        risk: Optional[str] = None,
        category: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Get aggregate counts only (no rows) for matching test results.

        Returns:
            dict: CIPP's Counts object (TotalResults, Passed, Failed, TenantsFailing,
            HighRiskFailed, ByTestType, ...). Empty dict if the server returned none.

        Example:
            counts = cipp.get_test_result_counts("CustomScript-1234")
            print(f"{counts['TenantsFailing']} tenants failing")
        """
        params = self._build_test_result_params(
            test_id=test_id,
            tenant_filter=tenant_filter,
            status=status,
            test_type=test_type,
            risk=risk,
            category=category,
            counts_only=True,
        )
        response = self.get("ListTestResultsTenants", params=params)
        if isinstance(response, dict):
            return response.get("Counts") or {}
        return {}
