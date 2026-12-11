"""cipppy - Python SDK for the CIPP API.

This package provides a Python SDK for interacting with a (self-hosted)
CIPP instance's HTTP API.

Basic usage:
    from cipppy import CIPPClient

    cipp = CIPPClient(
        base_url="https://cipp-xxxxx.azurewebsites.net",
        tenant_id="<CIPP tenant id>",
        client_id="<CIPP-API client id>",
        client_secret="<secret>",
    )
    # or: cipp = CIPPClient.from_env()

    tenants = cipp.get_tenants()
"""

import logging

from ._version import __version__
from .client import CIPPClient
from .exceptions import (
    APIError,
    AuthenticationError,
    CIPPError,
    ForbiddenError,
    GraphError,
    GraphThrottledError,
    NotFoundError,
    RateLimitError,
    ValidationError,
)
from .models import Tenant, TestResult

# Set up null handler (library best practice)
logging.getLogger(__name__).addHandler(logging.NullHandler())

__all__ = [
    "CIPPClient",
    "CIPPError",
    "APIError",
    "AuthenticationError",
    "ForbiddenError",
    "GraphError",
    "GraphThrottledError",
    "NotFoundError",
    "RateLimitError",
    "ValidationError",
    "Tenant",
    "TestResult",
    "__version__",
]
