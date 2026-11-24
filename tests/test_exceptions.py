"""Tests for the exception hierarchy."""

import pytest

from cipppy.exceptions import (
    APIError,
    AuthenticationError,
    CIPPError,
    ForbiddenError,
    NotFoundError,
    RateLimitError,
    ValidationError,
)


@pytest.mark.parametrize(
    "exc",
    [AuthenticationError, APIError, ForbiddenError, NotFoundError, RateLimitError, ValidationError],
)
def test_all_inherit_from_base(exc):
    assert issubclass(exc, CIPPError)


@pytest.mark.parametrize("exc", [ForbiddenError, NotFoundError, RateLimitError])
def test_http_errors_are_api_errors(exc):
    assert issubclass(exc, APIError)


def test_api_error_carries_status_and_response():
    e = APIError("msg", status_code=418, response={"x": 1})
    assert str(e) == "msg"
    assert e.status_code == 418
    assert e.response == {"x": 1}


def test_api_error_defaults():
    e = APIError("msg")
    assert e.status_code is None and e.response is None
