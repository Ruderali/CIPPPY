"""Data models for CIPP API responses."""

from .tenant import Tenant
from .test_result import TestResult

__all__ = [
    "Tenant",
    "TestResult",
]
