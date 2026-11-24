import json
import logging
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, List, Optional, TypeVar

from ..utils import parse_bool, parse_datetime

logger = logging.getLogger(__name__)

T = TypeVar("T")

_TEST_RESULT_KNOWN_FIELDS = {
    "Tenant",
    "TenantId",
    "TenantName",
    "RowKey",
    "Name",
    "Status",
    "Risk",
    "TestType",
    "Category",
    "Suite",
    "Pillar",
    "UserImpact",
    "ImplementationEffort",
    "LastRun",
    "Description",
    "ReturnType",
    "Enabled",
    "ResultMarkdown",
    "ResultDataJson",
}


@dataclass
class TestResult:
    """One stored CIPP test result for one tenant (a row from ListTestResultsTenants).

    For custom tests, RowKey is 'CustomScript-<script guid>' and ResultDataJson holds
    whatever the script returned (usually a JSON array of findings).
    """

    __test__ = False  # stop pytest trying to collect this as a test class

    Tenant: str
    RowKey: str
    Status: str = ""
    TenantId: str = ""
    TenantName: str = ""
    Name: str = ""
    Risk: str = ""
    TestType: str = ""
    Category: str = ""
    Suite: str = ""
    Pillar: str = ""
    UserImpact: str = ""
    ImplementationEffort: str = ""
    LastRun: Optional[datetime] = None
    Description: str = ""
    ReturnType: str = ""
    Enabled: Optional[bool] = None
    ResultMarkdown: Optional[str] = field(default=None, repr=False)
    ResultDataJson: Optional[str] = field(default=None, repr=False)
    _client: Optional[Any] = field(default=None, repr=False, compare=False)
    _result_data: Any = field(default=None, repr=False, compare=False)
    _result_data_loaded: bool = field(default=False, repr=False, compare=False)

    @classmethod
    def from_dict(cls, data: dict, client: Optional[Any] = None) -> "TestResult":
        """Create a TestResult from an API response dict, ignoring unknown fields."""
        filtered = {k: v for k, v in data.items() if k in _TEST_RESULT_KNOWN_FIELDS}
        filtered.setdefault("Tenant", data.get("PartitionKey", ""))
        filtered.setdefault("RowKey", "")
        filtered["LastRun"] = parse_datetime(filtered.get("LastRun") or data.get("Timestamp"))
        if "Enabled" in filtered:
            filtered["Enabled"] = parse_bool(filtered["Enabled"])
        # Normalise None -> "" for plain string fields so templates don't print "None"
        for key in (
            "Status",
            "TenantId",
            "TenantName",
            "Name",
            "Risk",
            "TestType",
            "Category",
            "Suite",
            "Pillar",
            "UserImpact",
            "ImplementationEffort",
            "Description",
            "ReturnType",
        ):
            if key in filtered and filtered[key] is None:
                filtered[key] = ""
        if not filtered.get("TenantName"):
            filtered["TenantName"] = filtered["Tenant"]
        filtered["_client"] = client
        return cls(**filtered)

    # ------------------------------------------------------------------
    # Derived properties
    # ------------------------------------------------------------------

    @property
    def test_id(self) -> str:
        """Alias for RowKey — the value passed as testId."""
        return self.RowKey

    @property
    def is_custom(self) -> bool:
        return self.RowKey.startswith("CustomScript-")

    @property
    def is_failed(self) -> bool:
        return self.Status.lower() == "failed"

    @property
    def is_passed(self) -> bool:
        return self.Status.lower() == "passed"

    def is_stale(self, max_age: timedelta = timedelta(hours=48)) -> bool:
        """True if the result is older than max_age (or has no LastRun at all)."""
        if self.LastRun is None:
            return True
        return datetime.now(timezone.utc) - self.LastRun > max_age

    @property
    def result_data(self) -> Any:
        """
        Parsed ResultDataJson (lazy, cached).

        Returns None if the blob is missing (e.g. fetched with summary_only=True) or invalid.
        """
        if not self._result_data_loaded:
            self._result_data = self._parse_result_data()
            self._result_data_loaded = True
        return self._result_data

    def _parse_result_data(self) -> Any:
        raw = self.ResultDataJson
        if raw is None:
            return None
        if not isinstance(raw, str):
            # Some versions may already deliver parsed JSON
            return raw
        if not raw.strip():
            return None
        try:
            return json.loads(raw)
        except ValueError as e:
            logger.warning(f"Invalid ResultDataJson for {self.Tenant}/{self.RowKey}: {e}")
            return None

    @property
    def has_result_data(self) -> bool:
        return self.ResultDataJson is not None

    def findings_as(self, factory: Callable[..., T], **kwargs) -> List[T]:
        """
        Parse result_data into model objects.

        Args:
            factory: Callable taking (item_dict, **kwargs), typically SomeModel.from_dict
            **kwargs: Passed through to the factory

        Returns:
            list: One object per dict in result_data. A single dict is treated as a
            one-item list; non-dict items are skipped.
        """
        data = self.result_data
        if data is None:
            return []
        if isinstance(data, dict):
            data = [data]
        if not isinstance(data, list):
            return []
        return [factory(item, **kwargs) for item in data if isinstance(item, dict)]
