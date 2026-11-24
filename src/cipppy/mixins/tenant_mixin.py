"""Tenant-related API methods with lazy-loaded caching."""

import logging
from typing import List, Optional

from cachetools import TTLCache

from ..exceptions import NotFoundError
from ..models.tenant import Tenant

logger = logging.getLogger(__name__)


class TenantMixin:
    """Tenant-related API methods with lazy-loaded caching."""

    # ========================================================================
    # CACHE MANAGEMENT
    # ========================================================================

    def _init_tenant_cache(self):
        """Initialize tenant cache if not already present."""
        if not hasattr(self, "_tenant_cache"):
            # Tenant list changes rarely — use a long TTL
            self._tenant_cache_ttl = getattr(self, "_tenant_cache_ttl", 3600)
            self._tenant_cache = TTLCache(maxsize=4, ttl=self._tenant_cache_ttl)
            logger.debug(f"Initialized tenant cache with TTL={self._tenant_cache_ttl}s")

    def set_tenant_cache_ttl(self, ttl_seconds: int):
        """
        Set the TTL for the tenant cache.

        Args:
            ttl_seconds: Cache time-to-live in seconds
        """
        logger.info(f"Setting tenant cache TTL to {ttl_seconds}s")
        self._tenant_cache_ttl = ttl_seconds
        if hasattr(self, "_tenant_cache"):
            self._tenant_cache = TTLCache(maxsize=4, ttl=ttl_seconds)

    def clear_tenant_cache(self):
        """Clear the tenant cache."""
        if hasattr(self, "_tenant_cache"):
            logger.info("Clearing tenant cache")
            self._tenant_cache.clear()

    def _fetch_tenants_fresh(self) -> List[Tenant]:
        """Fetch tenants from the API without caching."""
        logger.debug("Fetching tenants from ListTenants")
        data = self._unwrap(self.get("ListTenants"))
        tenants = [
            Tenant.from_dict(t, client=self)
            for t in data
            # Skip the "*All Tenants" selector pseudo-row some versions/params include
            if isinstance(t, dict) and t.get("defaultDomainName") != "AllTenants"
        ]
        logger.info(f"Fetched {len(tenants)} tenants")
        return tenants

    # ========================================================================
    # CORE TENANT METHODS
    # ========================================================================

    def get_tenants(self, use_cache: bool = True) -> List[Tenant]:
        """
        Get all tenants managed by CIPP.

        Args:
            use_cache: Whether to use the cache (default: True — tenants rarely change)

        Returns:
            list: List of Tenant objects

        Raises:
            APIError: If the API request fails

        Example:
            for t in cipp.get_tenants():
                print(f"{t.displayName} ({t.defaultDomainName})")
        """
        if not use_cache:
            return self._fetch_tenants_fresh()

        self._init_tenant_cache()
        cache_key = "tenants"
        if cache_key not in self._tenant_cache:
            logger.debug(f"Cache miss for {cache_key}, fetching from API")
            self._tenant_cache[cache_key] = self._fetch_tenants_fresh()
        else:
            logger.debug(f"Cache hit for {cache_key}")
        return self._tenant_cache[cache_key]

    def get_tenant(
        self,
        tenant_id: Optional[str] = None,
        domain: Optional[str] = None,
        name: Optional[str] = None,
        use_cache: bool = True,
    ) -> Tenant:
        """
        Get a specific tenant by ID, domain or display name.

        Priority: tenant_id > domain > name. Name matching tries exact (case-insensitive)
        first, then partial.

        Args:
            tenant_id: Entra tenant ID (customerId)
            domain: Default domain (e.g. contoso.onmicrosoft.com) or any listed domain
            name: Display name to search for
            use_cache: Whether to use the cached tenant list (default: True)

        Returns:
            Tenant: Matching tenant

        Raises:
            ValueError: If no lookup key is provided
            NotFoundError: If no tenant matches

        Example:
            t = cipp.get_tenant(name="Contoso")
        """
        if not tenant_id and not domain and not name:
            raise ValueError("Must provide tenant_id, domain or name")

        tenants = self.get_tenants(use_cache=use_cache)

        if tenant_id:
            needle = tenant_id.lower()
            for t in tenants:
                if t.customerId.lower() == needle:
                    return t
            raise NotFoundError(f"Tenant not found: {tenant_id}")

        if domain:
            needle = domain.lower()
            for t in tenants:
                if t.defaultDomainName.lower() == needle or needle in (
                    d.lower() for d in t.domains
                ):
                    return t
            raise NotFoundError(f"Tenant not found: {domain}")

        needle = name.lower()  # type: ignore[union-attr]
        for t in tenants:
            if t.displayName.lower() == needle:
                logger.debug(f"Found exact match: {t.displayName}")
                return t
        for t in tenants:
            if needle in t.displayName.lower():
                logger.debug(f"Found partial match: {t.displayName}")
                return t
        raise NotFoundError(f"Tenant not found: {name}")
