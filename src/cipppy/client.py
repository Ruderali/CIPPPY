"""CIPP API Client with modular functionality via mixins."""

import logging
import os
import time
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
from .mixins.graph_mixin import GraphMixin
from .mixins.tenant_mixin import TenantMixin
from .mixins.test_result_mixin import TestResultMixin

logger = logging.getLogger(__name__)

TOKEN_URL_TEMPLATE = "https://login.microsoftonline.com/{tenant_id}/oauth2/v2.0/token"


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


class CIPPClient(TenantMixin, TestResultMixin, DBCacheMixin, GraphMixin):
    """CIPP API Client with modular functionality via mixins."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        tenant_id: Optional[str] = None,
        client_id: Optional[str] = None,
        client_secret: Optional[str] = None,
        token_ttl: int = 3600,
        max_retries: int = 3,
        retry_backoff_base: int = 2,
        timeout: int = 60,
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
            max_retries: Number of retries on 429 rate limit responses (default: 3)
            retry_backoff_base: Base for exponential backoff in seconds (default: 2 -> 1s, 2s, 4s)
            timeout: Per-request timeout in seconds (default: 60; cross-tenant reads can be slow)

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

        - 429: exponential backoff, up to max_retries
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

                if status == 429 and attempt < self.max_retries:
                    wait = self.retry_backoff_base**attempt
                    logger.warning(
                        f"Rate limited on {method} {endpoint}, retrying in {wait}s "
                        f"(attempt {attempt + 1}/{self.max_retries})"
                    )
                    time.sleep(wait)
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
                raise APIError(
                    f"{method} request failed for {endpoint}: {e}",
                    status_code=status,
                    response=body,
                )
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
