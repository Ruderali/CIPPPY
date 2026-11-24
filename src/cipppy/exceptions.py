"""Custom exceptions for cipppy SDK."""

from typing import Any, Optional


class CIPPError(Exception):
    """Base exception for all CIPP API errors."""

    pass


class AuthenticationError(CIPPError):
    """Raised when authentication fails (token acquisition or 401)."""

    pass


class APIError(CIPPError):
    """Raised when API request fails."""

    def __init__(
        self,
        message: str,
        status_code: Optional[int] = None,
        response: Optional[Any] = None,
    ):
        """
        Initialize API error.

        Args:
            message: Error message
            status_code: HTTP status code
            response: Parsed API response body (dict/list), or raw text if not JSON
        """
        super().__init__(message)
        self.status_code = status_code
        self.response = response


class ForbiddenError(APIError):
    """
    Raised on 403.

    With CIPP this almost always means one of:
      - the CIPP-API client lacks the role the endpoint needs (e.g. Tenant.Reports.Read)
      - the caller's IP is not on the CIPP-API client's IP allowlist
    """

    pass


class NotFoundError(APIError):
    """Raised when resource is not found (404)."""

    pass


class RateLimitError(APIError):
    """Raised when rate limit is exceeded (429)."""

    pass


class ValidationError(CIPPError):
    """Raised when input validation fails."""

    pass
