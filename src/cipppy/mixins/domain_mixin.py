"""Domain email-authentication data: CIPP's Domain Analyser and live DNS health checks."""

import logging
from typing import Any, Dict, List

from ..exceptions import APIError

logger = logging.getLogger(__name__)

ALL_TENANTS = "AllTenants"


class DomainMixin:
    """
    CIPP's domain endpoints (role: Tenant.DomainAnalyser.Read).

    - get_domain_analyser(): CIPP's stored Domain Analyser results per domain (SPF, DMARC,
      DKIM, MX, DNSSEC, score). Refreshed by CIPP on its own schedule, so may lag DNS.
    - read_spf_record() / read_dkim_record() / read_dmarc_policy(): live DNS checks for one
      domain, resolved by CIPP (Google or Cloudflare resolver).
    """

    def get_domain_analyser(self, tenant_filter: str = ALL_TENANTS) -> List[Dict[str, Any]]:
        """
        Stored Domain Analyser results, one dict per domain, each with a "Tenant" key.

        Args:
            tenant_filter: Tenant default domain, or 'AllTenants' (default)

        Example:
            for d in cipp.get_domain_analyser():
                print(d["Domain"], d["DMARCActionPolicy"], d["SPFPassAll"])
        """
        rows = self._unwrap(self.get("ListDomainAnalyser", params={"tenantFilter": tenant_filter}))
        return [r for r in rows if isinstance(r, dict)]

    def domain_health(self, domain: str, action: str) -> Dict[str, Any]:
        """
        Run one live DNS health check for a domain (GET /api/ListDomainHealth).

        Only read-only actions are exposed by the convenience methods below. Note: CIPP's
        ReadDkimRecord SAVES selectors to its domain table when a `Selector` parameter is
        sent by a caller with Tenant.DomainAnalyser.ReadWrite, so this method never sends one.

        Args:
            domain: Domain name, e.g. 'contoso.com'
            action: e.g. 'ReadSpfRecord', 'ReadDkimRecord', 'ReadDmarcPolicy', 'ReadMXRecord'

        Returns:
            dict: The check result

        Raises:
            APIError: If CIPP rejects the request (e.g. invalid domain or action)
        """
        rows = self._unwrap(
            self.get("ListDomainHealth", params={"Action": action, "Domain": domain})
        )
        if not rows or not isinstance(rows[0], dict):
            raise APIError(f"Unexpected ListDomainHealth response for {action} {domain}")
        return rows[0]

    def read_spf_record(self, domain: str) -> Dict[str, Any]:
        """
        Live, recursively resolved SPF record.

        Returns keys incl. Record, RecordCount, LookupCount, AllMechanism, Status, IPAddresses
        (every IP the record authorises, includes and a/mx resolved), RecordList (one node per
        include, each with its own IPAddresses and RecordList), TypeLookups (a/mx results),
        ValidationPasses/Warns/Fails.

        Example:
            spf = cipp.read_spf_record("contoso.com")
            print(spf["LookupCount"], spf["AllMechanism"])
        """
        return self.domain_health(domain, "ReadSpfRecord")

    def read_dkim_record(self, domain: str) -> Dict[str, Any]:
        """
        Live DKIM records for the domain's known selectors (falls back to Microsoft's
        selector1/selector2). Returns keys incl. Selectors, Records ([{Selector, Record,
        PublicKey, ...}]), ValidationPasses/Warns/Fails. Read-only (no Selector parameter).
        """
        return self.domain_health(domain, "ReadDkimRecord")

    def read_dmarc_policy(self, domain: str) -> Dict[str, Any]:
        """Live DMARC record, parsed (policy, percentage, reporting addresses, validation)."""
        return self.domain_health(domain, "ReadDmarcPolicy")
