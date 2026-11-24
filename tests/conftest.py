"""Shared fixtures for cipppy test suite."""

import pytest
import responses

from cipppy import CIPPClient

BASE_URL = "https://cipp-test.azurewebsites.net"
API = f"{BASE_URL}/api"
TENANT_ID = "11111111-1111-1111-1111-111111111111"
CLIENT_ID = "22222222-2222-2222-2222-222222222222"
CLIENT_SECRET = "test-client-secret"
TOKEN_URL = f"https://login.microsoftonline.com/{TENANT_ID}/oauth2/v2.0/token"
FAKE_ACCESS_TOKEN = "fake-access-token-12345"

TOKEN_RESPONSE = {
    "token_type": "Bearer",
    "expires_in": 3599,
    "access_token": FAKE_ACCESS_TOKEN,
}


@pytest.fixture
def activate_responses():
    """Activate responses mocking with the token endpoint pre-registered."""
    with responses.RequestsMock(assert_all_requests_are_fired=False) as rsps:
        rsps.add(responses.POST, TOKEN_URL, json=TOKEN_RESPONSE, status=200)
        yield rsps


@pytest.fixture
def client():
    """Return a fresh CIPPClient. Auth is mocked by activate_responses."""
    return CIPPClient(
        base_url=BASE_URL,
        tenant_id=TENANT_ID,
        client_id=CLIENT_ID,
        client_secret=CLIENT_SECRET,
        retry_backoff_base=0,  # no real sleeping in tests
    )


def token_calls(rsps):
    return [c for c in rsps.calls if c.request.url == TOKEN_URL]
