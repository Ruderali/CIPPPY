# cipppy

A Python toolkit for the [CIPP](https://cipp.app) API. It follows the same structure as [npycentral](https://github.com/Ruderali/npycentral): a single client built from mixins, plus dataclass models.

> Status: early scaffold. It currently covers tenants, stored test results and the CIPP reporting-DB cache.

## Installation

```bash
pip install -e ".[dev]"          # library + test tooling
```

## Quick Start

```python
from cipppy import CIPPClient

cipp = CIPPClient(
    base_url="https://cipp-xxxxx.azurewebsites.net",  # Function App URL, not the front end
    tenant_id="<tenant id CIPP is registered in>",
    client_id="<CIPP-API client id>",
    client_secret="<secret>",
)
# or read CIPP_URL / CIPP_TENANT_ID / CIPP_CLIENT_ID / CIPP_CLIENT_SECRET:
cipp = CIPPClient.from_env()

for t in cipp.get_tenants():
    print(t.displayName, t.defaultDomainName)
```

### Getting API credentials

1. In CIPP, go to **Integrations > CIPP-API** and create an API client.
2. Give it the roles the endpoints you call need: `CIPP.Core.Read` for the DB cache (`ListDBCache`), and `Tenant.Reports.Read` for test results.
3. Add the IP you'll call from to that client's **IP allowlist**.
4. Send requests to the **Function App URL** (`*.azurewebsites.net`), not the front-end URL.

Auth uses OAuth2 client credentials against `login.microsoftonline.com/{tenant_id}` with scope `api://{client_id}/.default`. The client caches tokens and refreshes them automatically.

### Environment variables

| Variable | Purpose |
|---|---|
| `CIPP_URL` | Function App URL |
| `CIPP_TENANT_ID` | Tenant ID CIPP is registered in |
| `CIPP_CLIENT_ID` | CIPP-API client ID |
| `CIPP_CLIENT_SECRET` | CIPP-API client secret |

## Examples

### Cached tenant data (CIPP reporting DB)

CIPP caches Graph data nightly. Reading it makes no live Graph calls and is fast across all tenants.

```python
cipp.get_db_cache_types("contoso.onmicrosoft.com")           # what's cached
users = cipp.get_db_cache("Users", select=["id", "userPrincipalName", "accountEnabled"])
groups = cipp.get_db_cache_by_tenant("Groups")               # {tenant_domain: [records]}
fresh = cipp.get_db_cache_counts(cache_type="Users")         # per-tenant count + LastRefresh
```

### Stored test results across all tenants

```python
results = cipp.get_test_results("CustomScript-<guid>", status="Failed")
for r in results:
    print(r.TenantName, r.Status, r.LastRun, r.is_stale())

# Light read (drops the ResultMarkdown / ResultDataJson blobs server-side)
summary = cipp.get_test_results("CustomScript-<guid>", summary_only=True)

# Aggregates only
counts = cipp.get_test_result_counts("CustomScript-<guid>")
```

`TestResult.findings_as(SomeModel.from_dict)` parses any custom test's `ResultDataJson` into your own model.

## Error Handling

```python
from cipppy import CIPPError, APIError, AuthenticationError, ForbiddenError, NotFoundError

try:
    cipp.get_test_results("CustomScript-<guid>")
except ForbiddenError:
    ...  # missing role on the API client, or IP not allowlisted
except AuthenticationError:
    ...  # bad client id/secret/tenant
except APIError as e:
    print(e.status_code, e.response)
```

## Logging

```python
import logging
logging.basicConfig(level=logging.INFO)
logging.getLogger("cipppy").setLevel(logging.DEBUG)
```

## Development

```bash
pytest
ruff check src tests
black --check src tests
```

## License

MIT
