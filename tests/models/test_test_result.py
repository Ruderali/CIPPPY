"""Tests for the TestResult model."""

import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from cipppy.models.test_result import TestResult
from tests.factories import TEST_ID, make_result_item, make_test_result_data


@dataclass
class Item:
    """Stand-in consumer model for findings_as()."""

    Severity: str
    Item: str
    tag: str = ""

    @classmethod
    def from_dict(cls, data: dict, tag: str = "") -> "Item":
        return cls(Severity=data["Severity"], Item=data["Item"], tag=tag)


def test_basic_fields():
    r = TestResult.from_dict(make_test_result_data())
    assert r.Tenant == "contoso.onmicrosoft.com"
    assert r.test_id == TEST_ID
    assert r.is_custom and r.is_failed and not r.is_passed
    assert r.Enabled is True


def test_lastrun_parsed_with_7_digit_fraction():
    r = TestResult.from_dict(make_test_result_data())
    assert r.LastRun == datetime(2026, 11, 23, 2, 0, 0, 123456, tzinfo=timezone.utc)


def test_lastrun_falls_back_to_timestamp():
    r = TestResult.from_dict(make_test_result_data(LastRun=None))
    assert r.LastRun is not None


def test_tenant_falls_back_to_partition_key():
    data = make_test_result_data()
    del data["Tenant"]
    del data["TenantName"]
    r = TestResult.from_dict(data)
    assert r.Tenant == "contoso.onmicrosoft.com"
    assert r.TenantName == "contoso.onmicrosoft.com"


def test_enabled_string():
    assert TestResult.from_dict(make_test_result_data(Enabled="false")).Enabled is False


def test_none_strings_normalised():
    r = TestResult.from_dict(make_test_result_data(Risk=None, Category=None))
    assert r.Risk == "" and r.Category == ""


def test_is_stale():
    r = TestResult.from_dict(make_test_result_data())
    r.LastRun = datetime.now(timezone.utc) - timedelta(hours=1)
    assert not r.is_stale()
    r.LastRun = datetime.now(timezone.utc) - timedelta(days=3)
    assert r.is_stale()
    r.LastRun = None
    assert r.is_stale()


def test_result_data_parsed_and_cached():
    r = TestResult.from_dict(make_test_result_data(findings=[make_result_item()]))
    first = r.result_data
    assert isinstance(first, list) and first[0]["Severity"] == "High"
    assert r.result_data is first


def test_summary_only_has_no_data():
    r = TestResult.from_dict(make_test_result_data(summary_only=True))
    assert not r.has_result_data
    assert r.result_data is None
    assert r.findings_as(Item.from_dict) == []


def test_empty_and_invalid_json():
    assert TestResult.from_dict(make_test_result_data(ResultDataJson="  ")).result_data is None
    assert TestResult.from_dict(make_test_result_data(ResultDataJson="{nope")).result_data is None


def test_already_parsed_json_passthrough():
    r = TestResult.from_dict(make_test_result_data(ResultDataJson=[{"Severity": "High"}]))
    assert r.result_data == [{"Severity": "High"}]


def test_findings_as_single_dict_and_skips_non_dicts():
    single = TestResult.from_dict(
        make_test_result_data(ResultDataJson=json.dumps(make_result_item()))
    )
    assert len(single.findings_as(Item.from_dict)) == 1

    mixed = TestResult.from_dict(
        make_test_result_data(ResultDataJson=json.dumps([make_result_item(), "junk", 3]))
    )
    assert len(mixed.findings_as(Item.from_dict)) == 1

    scalar = TestResult.from_dict(make_test_result_data(ResultDataJson="42"))
    assert scalar.findings_as(Item.from_dict) == []


def test_findings_as_passes_kwargs():
    r = TestResult.from_dict(make_test_result_data())
    f = r.findings_as(Item.from_dict, tag="t")[0]
    assert f.tag == "t" and f.Item == "Example check"


def test_repr_hides_blobs():
    assert "ResultDataJson" not in repr(TestResult.from_dict(make_test_result_data()))
