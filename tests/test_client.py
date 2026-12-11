"""Tests for CIPPClient core: auth, HTTP verbs, error mapping, unwrapping."""

from urllib.parse import parse_qs

import pytest
import requests
import responses

from cipppy import CIPPClient
from cipppy.client import SecretString
from cipppy.exceptions import (
    APIError,
    AuthenticationError,
    ForbiddenError,
    NotFoundError,
    RateLimitError,
)
from tests.conftest import (
    API,
    BASE_URL,
    CLIENT_ID,
    CLIENT_SECRET,
    FAKE_ACCESS_TOKEN,
    TENANT_ID,
    TOKEN_URL,
    token_calls,
)

# ========================================================================
# CONSTRUCTION
# ========================================================================


class TestInit:
    def test_missing_args_raise(self):
        with pytest.raises(ValueError):
            CIPPClient(base_url=BASE_URL, tenant_id=TENANT_ID, client_id=CLIENT_ID)

    def test_trailing_slash_stripped(self):
        c = CIPPClient(BASE_URL + "/", TENANT_ID, CLIENT_ID, CLIENT_SECRET)
        assert c.base_url == BASE_URL

    def test_repr_hides_secret(self, client):
        assert CLIENT_SECRET not in repr(client)
        assert CLIENT_SECRET not in repr(vars(client))

    def test_secret_string(self):
        s = SecretString("x")
        assert str(s) == "**********"
        assert "x" not in repr(s)
        assert s.get_secret_value() == "x"

    def test_from_env(self, monkeypatch):
        monkeypatch.setenv("CIPP_URL", BASE_URL)
        monkeypatch.setenv("CIPP_TENANT_ID", TENANT_ID)
        monkeypatch.setenv("CIPP_CLIENT_ID", CLIENT_ID)
        monkeypatch.setenv("CIPP_CLIENT_SECRET", CLIENT_SECRET)
        c = CIPPClient.from_env(timeout=5)
        assert c.base_url == BASE_URL and c.timeout == 5

    def test_from_env_missing_raises(self, monkeypatch):
        for k in ("CIPP_URL", "CIPP_TENANT_ID", "CIPP_CLIENT_ID", "CIPP_CLIENT_SECRET"):
            monkeypatch.delenv(k, raising=False)
        with pytest.raises(ValueError):
            CIPPClient.from_env()


# ========================================================================
# AUTHENTICATION
# ========================================================================


class TestAuth:
    def test_token_request_shape(self, activate_responses, client):
        assert client.get_token() == FAKE_ACCESS_TOKEN
        body = parse_qs(token_calls(activate_responses)[0].request.body)
        assert body["grant_type"] == ["client_credentials"]
        assert body["client_id"] == [CLIENT_ID]
        assert body["client_secret"] == [CLIENT_SECRET]
        assert body["scope"] == [f"api://{CLIENT_ID}/.default"]

    def test_token_cached_across_calls(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/ListTenants", json=[], status=200)
        client.get("ListTenants")
        client.get("ListTenants")
        client.get("ListTenants")
        assert len(token_calls(activate_responses)) == 1

    def test_ttl_respects_expires_in(self, activate_responses, client):
        client.get_token()
        assert client.cache.ttl == 3599 - 60

    def test_bearer_header_sent(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/ListTenants", json=[], status=200)
        client.get("ListTenants")
        call = [c for c in activate_responses.calls if "ListTenants" in c.request.url][0]
        assert call.request.headers["Authorization"] == f"Bearer {FAKE_ACCESS_TOKEN}"

    def test_bad_credentials_raise_auth_error(self, client):
        with responses.RequestsMock() as rsps:
            rsps.add(
                responses.POST,
                TOKEN_URL,
                json={"error": "invalid_client", "error_description": "AADSTS7000215"},
                status=401,
            )
            with pytest.raises(AuthenticationError, match="AADSTS7000215"):
                client.get_token()

    def test_token_endpoint_500_raises_api_error(self, client):
        with responses.RequestsMock() as rsps:
            rsps.add(responses.POST, TOKEN_URL, body="boom", status=500)
            with pytest.raises(APIError) as exc:
                client.get_token()
            assert exc.value.status_code == 500

    def test_missing_access_token_raises(self, client):
        with responses.RequestsMock() as rsps:
            rsps.add(responses.POST, TOKEN_URL, json={"expires_in": 3600}, status=200)
            with pytest.raises(AuthenticationError):
                client.get_token()

    def test_network_error_raises_api_error(self, client):
        with responses.RequestsMock() as rsps:
            rsps.add(responses.POST, TOKEN_URL, body=requests.ConnectionError("down"))
            with pytest.raises(APIError, match="Network error"):
                client.get_token()

    def test_401_clears_token_and_retries_once(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/ListTenants", status=401)
        activate_responses.add(responses.GET, f"{API}/ListTenants", json=[{"a": 1}], status=200)
        assert client.get("ListTenants") == [{"a": 1}]
        assert len(token_calls(activate_responses)) == 2

    def test_repeated_401_raises(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/ListTenants", status=401)
        activate_responses.add(responses.GET, f"{API}/ListTenants", status=401)
        with pytest.raises(AuthenticationError):
            client.get("ListTenants")


# ========================================================================
# HTTP + ERROR MAPPING
# ========================================================================


class TestHttp:
    def test_get_passes_params(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/Thing", json={"ok": True}, status=200)
        client.get("Thing", params={"tenantFilter": "contoso.onmicrosoft.com"})
        call = [c for c in activate_responses.calls if "/Thing" in c.request.url][0]
        assert "tenantFilter=contoso.onmicrosoft.com" in call.request.url

    def test_post_sends_json(self, activate_responses, client):
        activate_responses.add(responses.POST, f"{API}/Thing", json={"ok": True}, status=200)
        assert client.post("Thing", {"x": 1}) == {"ok": True}
        call = [c for c in activate_responses.calls if "/Thing" in c.request.url][0]
        assert call.request.headers["Content-Type"] == "application/json"
        assert call.request.body == b'{"x": 1}'

    @pytest.mark.parametrize("method", ["PUT", "PATCH"])
    def test_put_patch(self, activate_responses, client, method):
        activate_responses.add(method, f"{API}/Thing", json={"ok": True}, status=200)
        fn = getattr(client, method.lower())
        assert fn("Thing", {"x": 1}) == {"ok": True}

    def test_delete_empty_body(self, activate_responses, client):
        activate_responses.add(responses.DELETE, f"{API}/Thing", body="", status=204)
        assert client.delete("Thing") == {"success": True}

    def test_429_retries_then_succeeds(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/Thing", status=429)
        activate_responses.add(responses.GET, f"{API}/Thing", status=429)
        activate_responses.add(responses.GET, f"{API}/Thing", json={"ok": True}, status=200)
        assert client.get("Thing") == {"ok": True}

    def test_429_exhausted_raises(self, activate_responses, client):
        for _ in range(client.max_retries + 1):
            activate_responses.add(responses.GET, f"{API}/Thing", status=429)
        with pytest.raises(RateLimitError):
            client.get("Thing")

    def test_403_raises_forbidden_with_hint(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/Thing", json={"Error": "no"}, status=403)
        with pytest.raises(ForbiddenError, match="allowlist") as exc:
            client.get("Thing")
        assert exc.value.status_code == 403
        assert exc.value.response == {"Error": "no"}

    def test_404_raises_not_found(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/Thing", status=404)
        with pytest.raises(NotFoundError):
            client.get("Thing")

    def test_500_raises_api_error_with_text_body(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/Thing", body="kaboom", status=500)
        with pytest.raises(APIError) as exc:
            client.get("Thing")
        assert exc.value.status_code == 500
        assert exc.value.response == "kaboom"

    def test_network_error(self, activate_responses, client):
        activate_responses.add(responses.GET, f"{API}/Thing", body=requests.ConnectionError("down"))
        with pytest.raises(APIError, match="Network error"):
            client.get("Thing")


# ========================================================================
# UNWRAP
# ========================================================================


class TestUnwrap:
    @pytest.mark.parametrize(
        "payload,expected",
        [
            (None, []),
            ([], []),
            ([{"a": 1}], [{"a": 1}]),
            ({"Results": [{"a": 1}]}, [{"a": 1}]),
            ({"Results": [{"a": 1}], "Counts": {"Failed": 1}}, [{"a": 1}]),
            ({"Results": None}, []),
            ({"Results": {"a": 1}}, [{"a": 1}]),
            ({"a": 1}, [{"a": 1}]),
        ],
    )
    def test_unwrap(self, payload, expected):
        assert CIPPClient._unwrap(payload) == expected


# ========================================================================
# RETRIES / BACKOFF
# ========================================================================


@pytest.fixture
def sleeps(monkeypatch):
    """Record waits instead of sleeping."""
    waits = []
    monkeypatch.setattr("cipppy.client.time.sleep", lambda s: waits.append(s))
    return waits


@pytest.fixture
def slow_client():
    """Real backoff settings (base 2, no jitter) so waits can be asserted."""
    return CIPPClient(BASE_URL, TENANT_ID, CLIENT_ID, CLIENT_SECRET, retry_jitter=0)


class TestRetries:
    def test_retry_after_seconds_is_honoured(self, activate_responses, slow_client, sleeps):
        activate_responses.add(
            responses.GET, f"{API}/Thing", status=429, headers={"Retry-After": "7"}
        )
        activate_responses.add(responses.GET, f"{API}/Thing", json={"ok": True}, status=200)
        assert slow_client.get("Thing") == {"ok": True}
        assert sleeps == [7.0]

    def test_retry_after_http_date(self, activate_responses, slow_client, sleeps):
        from datetime import datetime, timedelta, timezone
        from email.utils import format_datetime

        when = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=30), usegmt=True)
        activate_responses.add(
            responses.GET, f"{API}/Thing", status=503, headers={"Retry-After": when}
        )
        activate_responses.add(responses.GET, f"{API}/Thing", json={"ok": True}, status=200)
        slow_client.get("Thing")
        assert 25 <= sleeps[0] <= 30

    def test_retry_after_capped_at_max_backoff(self, activate_responses, sleeps):
        c = CIPPClient(BASE_URL, TENANT_ID, CLIENT_ID, CLIENT_SECRET, max_backoff=5)
        activate_responses.add(
            responses.GET, f"{API}/Thing", status=429, headers={"Retry-After": "3600"}
        )
        activate_responses.add(responses.GET, f"{API}/Thing", json={}, status=200)
        c.get("Thing")
        assert sleeps == [5]

    def test_exponential_backoff_without_retry_after(self, activate_responses, slow_client, sleeps):
        for _ in range(3):
            activate_responses.add(responses.GET, f"{API}/Thing", status=429)
        activate_responses.add(responses.GET, f"{API}/Thing", json={}, status=200)
        slow_client.get("Thing")
        assert sleeps == [1, 2, 4]

    def test_jitter_adds_up_to_fraction(self, slow_client):
        slow_client.retry_jitter = 0.25
        waits = [slow_client._backoff(2) for _ in range(50)]
        assert all(4 <= w <= 5 for w in waits) and len(set(waits)) > 1

    @pytest.mark.parametrize("status", [502, 503, 504])
    def test_transient_5xx_retried_for_get(self, activate_responses, slow_client, sleeps, status):
        activate_responses.add(responses.GET, f"{API}/Thing", status=status)
        activate_responses.add(responses.GET, f"{API}/Thing", json={"ok": 1}, status=200)
        assert slow_client.get("Thing") == {"ok": 1} and len(sleeps) == 1

    def test_transient_5xx_not_retried_for_post(self, activate_responses, slow_client, sleeps):
        activate_responses.add(responses.POST, f"{API}/Thing", status=503)
        with pytest.raises(APIError) as exc:
            slow_client.post("Thing", {"x": 1})
        assert exc.value.status_code == 503 and sleeps == []

    def test_429_still_retried_for_post(self, activate_responses, slow_client, sleeps):
        activate_responses.add(responses.POST, f"{API}/Thing", status=429)
        activate_responses.add(responses.POST, f"{API}/Thing", json={"ok": 1}, status=200)
        assert slow_client.post("Thing", {"x": 1}) == {"ok": 1} and sleeps == [1]

    def test_timeout_retried_for_get_then_succeeds(self, activate_responses, slow_client, sleeps):
        activate_responses.add(responses.GET, f"{API}/Thing", body=requests.ReadTimeout("slow"))
        activate_responses.add(responses.GET, f"{API}/Thing", json={"ok": 1}, status=200)
        assert slow_client.get("Thing") == {"ok": 1} and sleeps == [1]

    def test_timeout_not_retried_for_post(self, activate_responses, slow_client, sleeps):
        activate_responses.add(responses.POST, f"{API}/Thing", body=requests.ReadTimeout("slow"))
        with pytest.raises(APIError, match="Network error"):
            slow_client.post("Thing", {"x": 1})
        assert sleeps == []

    def test_retries_exhausted_reports_count(self, activate_responses, slow_client, sleeps):
        activate_responses.add(responses.GET, f"{API}/Thing", body=requests.ConnectionError("down"))
        with pytest.raises(APIError, match="after 3 retries"):
            slow_client.get("Thing")
        assert sleeps == [1, 2, 4]

    def test_retry_budget_shared_across_kinds(self, activate_responses, slow_client, sleeps):
        activate_responses.add(responses.GET, f"{API}/Thing", status=429)
        activate_responses.add(responses.GET, f"{API}/Thing", status=503)
        activate_responses.add(responses.GET, f"{API}/Thing", body=requests.ReadTimeout("x"))
        activate_responses.add(responses.GET, f"{API}/Thing", status=502)
        with pytest.raises(APIError) as exc:
            slow_client.get("Thing")
        assert exc.value.status_code == 502 and len(sleeps) == 3

    def test_genuine_errors_not_retried(self, activate_responses, slow_client, sleeps):
        activate_responses.add(responses.GET, f"{API}/Thing", body="nope", status=500)
        with pytest.raises(APIError):
            slow_client.get("Thing")
        assert sleeps == []
