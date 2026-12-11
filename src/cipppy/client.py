"""CIPP API Client with modular functionality via mixins."""

import logging
import os
import random
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from typing import Any, Dict, Optional

import requests
from cachetools import TTLCache

from .exceptions import (
    APIError,
    AuthenticationError,
    ForbiddenError,
    NotFoundError,
    RateLimitError,
)
from .mixins.db_cache_mixin import DBCacheMixin
from .mixins.domain_mixin import DomainMixin
from .mixins.graph_mixin import GraphMixin
from .mixins.tenant_mixin import TenantMixin
from .mixins.test_result_mixin import TestResultMixin

logger = logging.getLogger(__name__)

TOKEN_URL_TEMPLATE = "https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"

# Gateway / host-busy responses from the CIPP Function App (cold starts, overload)
TRANSIENT_STATUSES = (502, 503, 504)
# Methods safe to repeat after a transient failure: the first attempt may already have
# been processed, so non-idempotent calls (POST/PATCH/DELETE) are never retried for these
IDEMPOTENT_METHODS = ("GET", "HEAD")


class SecretString:
    """A string wrapper that hides its value in string representations."""

    __slots__ = ("_value",)

    def __init__(self, value: str):
        self._value = value

    def get_secret_value(self) -> str:
        """Explicitly retrieve the secret value."""
        return self._value

    def __repr__(self) -> str:
        return "SecretString('**********')"

    def __str__(self) -> str:
        return "**********"


def _response_body(response: Optional[requests.Response]) -> Any:
    """Best-effort parse of an error response body (JSON, else text)."""
    if response is None:
        return None
    try:
        return response.json()
    except ValueError:
        return response.text or None


class CIPPClient(TenantMixin, TestResultMixin, DBCacheMixin, GraphMixin, DomainMixin):
    """CIPP API Client with modular functionality via mixins."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        tenant_id: Optional[str] = None,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        token_ttl: int = 3600,
        max_retries: int = 3,
        retry_backoff_base: float = 2,
        timeout: int = 60,
        max_backoff: float = 60,
        retry_jitter: float = 0.25,
        graph_retries: int = 0,
    ):
        """
        Initialize CIPP API client.

        Args:
            base_url: CIPP Function App URL (e.g. https://cipp-xxxxx.azurewebsites.net).
                Use the Function App URL, not the CIPP front-end URL.
            tenant_id: Entra tenant ID that CIPP is registered in (token authority)
            client_id: Application (client) ID from CIPP > Integrations > CIPP-API
            client_secret: Client secret for that application
            token_ttl: Upper bound for access token cache TTL in seconds (default: 3600)
            max_retries: Retries for retryable failures (default: 3):
                429 on any method; 502/503/504, timeouts and connection errors on GET only
            retry_backoff_base: Base for exponential backoff in seconds (default: 2 -> 1s, 2s, 4s)
            timeout: Per-request timeout in seconds (default: 60; cross-tenant reads can be slow)
            max_backoff: Upper bound for any single wait, incl. Retry-After (default: 60s)
            retry_jitter: Random extra wait, as a fraction of the backoff (default: 0.25)
            graph_retries: Extra retries for Graph throttling reported through CIPP's Graph
                passthrough (default: 0, since CIPP already retries Graph throttling itself)

        Raises:
            ValueError: If any required credential is not provided
        """
        if not base_url or not tenant_id or not client_id or not client_secret:
            raise ValueError("base_url, tenant_id, client_id and client_secret must be provided")

        # API Configuration
        self.base_url = base_url.rstrip("/")
        self.tenant_id = tenant_id
        self.client_id = client_id
        self._client_secret = SecretString(client_secret)

        # Configuration
        self.token_ttl = token_ttl
        self.timeout = timeout
        self.cache: TTLCache = TTLCache(maxsize=2, ttl=token_ttl)

        # Retry configuration
        self.max_retries = max_retries
        self.retry_backoff_base = retry_backoff_base
        self.max_backoff = max_backoff
        self.retry_jitter = retry_jitter
        self.graph_retries = graph_retries

    @classmethod
    def from_env(cls, prefix: str = "CIPP_", **kwargs) -> "CIPPClient":
        """
        Build a client from environment variables.

        Reads {prefix}URL, {prefix}TENANT_ID, {prefix}CLIENT_ID and {prefix}CLIENT_SECRET.
        Extra keyword arguments are passed through to __init__.

        Example:
            cipp = CIPPClient.from_env()
        """
        return cls(
            base_url=os.environ.get(f"{prefix}URL"),
            tenant_id=os.environ.get(f"{prefix}TENANT_ID"),
            client_id=os.environ.get(f"{prefix}CLIENT_ID"),
            client_secret=os.environ.get(f"{prefix}CLIENT_SECRET"),
            **kwargs,
        )

    def __repr__(self) -> str:
        return f"CIPPClient(base_url='{self.base_url}')"

    # ========================================================================
    # AUTHENTICATION METHODS
    # ========================================================================

    def _get_auth(self) -> Dict[str, Any]:
        """
        Acquire an access token via OAuth2 client credentials.

        Returns:
            dict: access_token (SecretString) and expiry_seconds

        Raises:
            AuthenticationError: If the token endpoint rejects the credentials
            APIError: If the request fails
        """
        url = TOKEN_URL_TEMPLATE.format(tenant_id=self.tenant_id)
        data = {
            "grant_type": "client_credentials",
            "client_id": self.client_id,
            "client_secret": self._client_secret.get_secret_value(),
            "scope": f"api://{self.client_id}/.default",
        }

        try:
            response = requests.post(url, data=data, timeout=self.timeout)
            response.raise_for_status()
            body = response.json()
        except requests.HTTPError as e:
            body = _response_body(e.response)
            detail = body.get("error_description", e) if isinstance(body, dict) else e
            logger.error(f"Token acquisition failed: {detail}")
            if e.response is not None and e.response.status_code in (400, 401):
                raise AuthenticationError(f"Client credentials authentication failed: {detail}")
            raise APIError(
                f"Token request failed: {detail}",
                status_code=e.response.status_code if e.response is not None else None,
                response=body,
            )
        except requests.RequestException as e:
            logger.error(f"Token request error: {e}")
            raise APIError(f"Network error during authentication: {e}")

        token = body.get("access_token")
        if not token:
            raise AuthenticationError("Token endpoint returned no access_token")

        return {
            "access_token": SecretString(token),
            "expiry_seconds": int(body.get("expires_in", 3600)),
        }

    def get_token(self) -> str:
        """
        Return a cached access token, or fetch a new one if expired.

        The cache TTL is the smaller of token_ttl and the token's own lifetime minus 60s,
        so we never send a token that is about to expire.

        Returns:
            str: Valid access token

        Raises:
            AuthenticationError: If authentication fails
            APIError: If the request fails
        """
        if "tokens" not in self.cache:
            tokens = self._get_auth()
            ttl = max(1, min(self.token_ttl, tokens["expiry_seconds"] - 60))
            if ttl != self.cache.ttl:
                self.cache = TTLCache(maxsize=2, ttl=ttl)
            self.cache["tokens"] = tokens
        return self.cache["tokens"]["access_token"].get_secret_value()

    def clear_token(self) -> None:
        """Drop the cached access token so the next request re-authenticates."""
        self.cache.clear()

    # ========================================================================
    # RETRY HELPERS
    # ========================================================================

    def _backoff(self, attempt: int, retry_after: Optional[float] = None) -> float:
        """Seconds to wait before retry `attempt` (0-based): Retry-After if the server gave
        one, else exponential backoff plus jitter; always capped at max_backoff."""
        if retry_after is not None:
            return max(0.0, min(retry_after, self.max_backoff))
        base = self.retry_backoff_base**attempt if self.retry_backoff_base else 0.0
        wait = base * (1 + random.uniform(0, self.retry_jitter)) if base else 0.0
        return min(wait, self.max_backoff)

    @staticmethod
    def _retry_after(response: Optional[requests.Response]) -> Optional[float]:
        """Parse a Retry-After header (delta-seconds or HTTP date). None if absent/invalid."""
        if response is None:
            return None
        value = response.headers.get("Retry-After")
        if not value:
            return None
        try:
            return float(value)
        except ValueError:
            pass
        try:
            when = parsedate_to_datetime(value)
        except (TypeError, ValueError):
            return None
        if when.tzinfo is None:
            when = when.replace(tzinfo=timezone.utc)
        return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())

    def _sleep_before_retry(
        self,
        method: str,
        endpoint: str,
        reason: str,
        attempt: int,
        retry_after: Optional[float] = None,
    ) -> None:
        wait = self._backoff(attempt, retry_after)
        logger.warning(
            f"{reason} on {method} {endpoint}, retrying in {wait:.1f}s "
            f"(attempt {attempt + 1}/{self.max_retries})"
        )
        time.sleep(wait)

    # ========================================================================
    # BASE HTTP METHODS
    # ========================================================================

    def _request(
        self,
        method: str,
        endpoint: str,
        params: Optional[Dict[str, Any]] = None,
        data: Optional[Any] = None,
    ) -> Any:
        """
        Perform an authenticated request with retry and error mapping.

        - 429 (any method): wait Retry-After if given, else exponential backoff + jitter
        - 502/503/504, timeouts, connection errors (GET only): same backoff
        - all waits capped at max_backoff; at most max_retries retries in total
        - 401: clear token and retry once (token may have been revoked/rotated)
        - 401/403/404: mapped to typed exceptions
        - other HTTP errors: APIError

        Args:
            method: HTTP method
            endpoint: API endpoint (without /api/ prefix)
            params: Query parameters
            data: JSON body

        Returns:
            Parsed JSON response, or {"success": True} for an empty body
        """
        url = f"{self.base_url}/api/{endpoint.lstrip('/')}"
        reauthed = False
        attempt = 0
        idempotent = method.upper() in IDEMPOTENT_METHODS

        while True:
            headers = {"Authorization": f"Bearer {self.get_token()}"}
            if data is not None:
                headers["Content-Type"] = "application/json"

            try:
                response = requests.request(
                    method,
                    url,
                    headers=headers,
                    params=params or None,
                    json=data,
                    timeout=self.timeout,
                )
                response.raise_for_status()
                if not response.content:
                    return {"success": True}
                return response.json()
            except requests.HTTPError as e:
                status = e.response.status_code if e.response is not None else None
                body = _response_body(e.response)

                retryable = status == 429 or (status in TRANSIENT_STATUSES and idempotent)
                if retryable and attempt < self.max_retries:
                    reason = "Rate limited (429)" if status == 429 else f"Transient {status}"
                    self._sleep_before_retry(
                        method, endpoint, reason, attempt, self._retry_after(e.response)
                    )
                    attempt += 1
                    continue

                if status == 401 and not reauthed:
                    logger.info(f"401 on {method} {endpoint}, refreshing token and retrying once")
                    self.clear_token()
                    reauthed = True
                    continue

                logger.error(f"HTTP error for {method} {endpoint}: {e}")
                if body is not None:
                    logger.debug(f"Error details: {body}")

                if status == 401:
                    raise AuthenticationError(f"Authentication failed for {endpoint}: {e}")
                if status == 403:
                    raise ForbiddenError(
                        f"Forbidden for {endpoint}: check the CIPP-API client has the required "
                        f"role (e.g. Tenant.Reports.Read) and this IP is on its allowlist",
                        status_code=403,
                        response=body,
                    )
                if status == 404:
                    raise NotFoundError(
                        f"Resource not found: {endpoint}", status_code=404, response=body
                    )
                if status == 429:
                    raise RateLimitError(
                        f"Rate limit exceeded for {endpoint} after {self.max_retries} retries",
                        status_code=429,
                        response=body,
                    )
                retried = f" after {attempt} retries" if attempt else ""
                raise APIError(
                    f"{method} request failed for {endpoint}{retried}: {e}",
                    status_code=status,
                    response=body,
                )
            except (requests.Timeout, requests.ConnectionError) as e:
                if idempotent and attempt < self.max_retries:
                    kind = "Timeout" if isinstance(e, requests.Timeout) else "Connection error"
                    self._sleep_before_retry(method, endpoint, kind, attempt)
                    attempt += 1
                    continue
                logger.error(f"Request failed for {method} {endpoint}: {e}")
                retried = f" after {attempt} retries" if attempt else ""
                raise APIError(f"Network error for {endpoint}{retried}: {e}")
            except requests.RequestException as e:
                logger.error(f"Request failed for {method} {endpoint}: {e}")
                raise APIError(f"Network error for {endpoint}: {e}")

    def get(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Any:
        """
        Perform a GET request to the CIPP API.

        Args:
            endpoint: API endpoint (without /api/ prefix), e.g. "ListTenants"
            params: Query parameters

        Returns:
            JSON response from the API

        Raises:
            AuthenticationError: If authentication fails (401)
            ForbiddenError: If role/IP allowlist denies access (403)
            NotFoundError: If resource is not found (404)
            RateLimitError: If rate limit is exceeded (429)
            APIError: For other API errors
        """
        return self._request("GET", endpoint, params=params)

    def post(
        self,
        endpoint: str,
        data: Optional[Any] = None,
        params: Optional[Dict[str, Any]] = None,
    ) -> Any:
        """Perform a POST request. See get() for raised exceptions."""
        return self._request("POST", endpoint, params=params, data=data)

    def put(self, endpoint: str, data: Any) -> Any:
        """Perform a PUT request. See get() for raised exceptions."""
        return self._request("PUT", endpoint, data=data)

    def patch(self, endpoint: str, data: Any) -> Any:
        """Perform a PATCH request. See get() for raised exceptions."""
        return self._request("PATCH", endpoint, data=data)

    def delete(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> Any:
        """Perform a DELETE request. See get() for raised exceptions."""
        return self._request("DELETE", endpoint, params=params)

    # ========================================================================
    # RESPONSE HELPERS
    # ========================================================================

    @staticmethod
    def _unwrap(payload: Any) -> list:
        """
        Normalise a CIPP list response to a plain list.

        CIPP endpoints are inconsistent across versions: some return a bare JSON array,
        others wrap it as {"Results": [...]} (optionally alongside "Counts"/"Metadata").
        A single object is returned as a one-item list; None/empty as [].
        """
        if payload is None:
            return []
        if isinstance(payload, list):
            return payload
        if isinstance(payload, dict):
            if "Results" in payload:
                results = payload["Results"]
                if results is None:
                    return []
                return results if isinstance(results, list) else [results]
            return [payload]
        return [payload]
