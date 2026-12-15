"""OAuth sign-in for the Claude connector (claude.ai custom connectors)."""
import base64
import hashlib
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.mcp_server import mcp_lifespan
from app.models.mcp_grant import utcnow
from app.services import mcp_oauth

CALLBACK = "https://claude.ai/api/mcp/auth_callback"
VERIFIER = "v" * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip("=")
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture
def mc(monkeypatch):
    monkeypatch.setattr(settings, "mcp_enabled", True)
    monkeypatch.setattr(app.router, "lifespan_context", lambda _app: mcp_lifespan())
    with TestClient(app, follow_redirects=False) as c:
        yield c


def _register(c, **extra):
    r = c.post("/api/mcp-oauth/register", json={
        "client_name": "Claude", "redirect_uris": [CALLBACK], "token_endpoint_auth_method": "none",
        "grant_types": ["authorization_code", "refresh_token"], "response_types": ["code"], **extra,
    })
    assert r.status_code == 201, r.text
    return r.json()


def _authorize(c, client, scope=None):
    params = {
        "response_type": "code", "client_id": client["client_id"], "redirect_uri": CALLBACK,
        "code_challenge": CHALLENGE, "code_challenge_method": "S256", "state": "st8",
    }
    if scope:
        params["scope"] = scope
    r = c.get("/api/mcp-oauth/authorize", params=params)
    assert r.status_code == 302, r.text
    location = urlparse(r.headers["location"])
    assert location.path == "/connect"
    return parse_qs(location.query)["request"][0]


def _approve(c, h, request_id, write=False, approve=True):
    r = c.post(f"/api/mcp-auth/oauth-requests/{request_id}", json={"approve": approve, "write": write}, headers=h)
    assert r.status_code == 200, r.text
    return parse_qs(urlparse(r.json()["redirect_url"]).query)


def _exchange(c, client, code, verifier=VERIFIER):
    return c.post("/api/mcp-oauth/token", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": CALLBACK,
        "client_id": client["client_id"], "code_verifier": verifier,
    })


def _refresh(c, client, refresh_token):
    return c.post("/api/mcp-oauth/token", data={
        "grant_type": "refresh_token", "refresh_token": refresh_token, "client_id": client["client_id"],
    })


def _connect(c, h, write=False):
    client = _register(c)
    query = _approve(c, h, _authorize(c, client), write=write)
    assert query["state"] == ["st8"]
    r = _exchange(c, client, query["code"][0])
    assert r.status_code == 200, r.text
    return client, r.json()


def _rpc(c, token, method, params=None):
    return c.post("/api/mcp/", headers={**MCP_HEADERS, "Authorization": f"Bearer {token}"},
                  json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def test_everything_404s_while_mcp_is_off(client, auth_headers):
    for path in ("/.well-known/oauth-protected-resource/api/mcp", "/.well-known/oauth-authorization-server"):
        assert client.get(path).status_code == 404, path
    assert client.post("/api/mcp-oauth/register", json={"redirect_uris": [CALLBACK]}).status_code == 404
    assert client.get("/api/mcp-auth/oauth-requests/x", headers=auth_headers).status_code == 404


def test_discovery_documents(mc, auth_headers):
    resource = mc.get("/.well-known/oauth-protected-resource/api/mcp").json()
    assert resource["resource"] == "http://testserver/api/mcp"
    assert resource["authorization_servers"] == ["http://testserver"]
    server = mc.get("/.well-known/oauth-authorization-server").json()
    assert server["issuer"] == "http://testserver"
    assert server["authorization_endpoint"] == "http://testserver/api/mcp-oauth/authorize"
    assert server["token_endpoint"] == "http://testserver/api/mcp-oauth/token"
    assert server["registration_endpoint"] == "http://testserver/api/mcp-oauth/register"
    assert server["code_challenge_methods_supported"] == ["S256"]


def test_discovery_uses_the_forwarded_host_or_public_url(mc, auth_headers, monkeypatch):
    headers = {"x-forwarded-host": "cards.example.com", "x-forwarded-proto": "https"}
    assert mc.get("/.well-known/oauth-authorization-server", headers=headers).json()["issuer"] == "https://cards.example.com"
    monkeypatch.setattr(settings, "public_url", "https://plan.example.org/")
    assert mc.get("/.well-known/oauth-authorization-server").json()["issuer"] == "https://plan.example.org"


def test_full_flow_reads_and_records(mc, auth_headers):
    client, tokens = _connect(mc, auth_headers, write=True)
    assert tokens["token_type"] == "Bearer" and tokens["expires_in"] == 3600
    assert tokens["scope"] == "credits:read credits:write"
    assert _rpc(mc, tokens["access_token"], "tools/list").status_code == 200
    grants = mc.get("/api/mcp-auth/grants", headers=auth_headers).json()
    assert [(g["label"], g["scopes"]) for g in grants] == [("Claude", ["credits:read", "credits:write"])]


def test_read_only_approval_cannot_record(mc, auth_headers):
    _, tokens = _connect(mc, auth_headers, write=False)
    r = _rpc(mc, tokens["access_token"], "tools/call",
             {"name": "record_credit_usage", "arguments": {"benefit_id": 1, "amount_cents": 100}})
    assert r.json()["result"]["isError"] and "may only read" in r.text


def test_consent_page_shows_the_client(mc, auth_headers):
    request_id = _authorize(mc, _register(mc), scope="credits:read credits:write")
    r = mc.get(f"/api/mcp-auth/oauth-requests/{request_id}", headers=auth_headers)
    assert r.json() == {"client_name": "Claude", "redirect_host": "claude.ai", "write_requested": True}


def test_consent_needs_sign_in(mc, auth_headers):
    request_id = _authorize(mc, _register(mc))
    assert mc.get(f"/api/mcp-auth/oauth-requests/{request_id}").status_code == 401
    assert mc.post(f"/api/mcp-auth/oauth-requests/{request_id}", json={"approve": True}).status_code == 401


def test_deny_sends_access_denied_and_forgets_the_request(mc, auth_headers):
    request_id = _authorize(mc, _register(mc))
    query = _approve(mc, auth_headers, request_id, approve=False)
    assert query == {"error": ["access_denied"], "state": ["st8"]}
    assert mc.get(f"/api/mcp-auth/oauth-requests/{request_id}", headers=auth_headers).status_code == 404


def test_request_cannot_be_answered_twice_or_after_expiry(mc, auth_headers, monkeypatch):
    client = _register(mc)
    request_id = _authorize(mc, client)
    _approve(mc, auth_headers, request_id)
    assert mc.post(f"/api/mcp-auth/oauth-requests/{request_id}", json={"approve": True}, headers=auth_headers).status_code == 404
    late = _authorize(mc, client)
    monkeypatch.setattr(mcp_oauth, "utcnow", lambda: utcnow() + timedelta(minutes=11))
    assert mc.get(f"/api/mcp-auth/oauth-requests/{late}", headers=auth_headers).status_code == 404


def test_code_is_single_use_and_needs_the_pkce_verifier(mc, auth_headers):
    client = _register(mc)
    code = _approve(mc, auth_headers, _authorize(mc, client))["code"][0]
    assert _exchange(mc, client, code, verifier="w" * 64).json()["error"] == "invalid_grant"
    assert _exchange(mc, client, code).status_code == 200
    assert _exchange(mc, client, code).json()["error"] == "invalid_grant"


def test_code_belongs_to_its_client(mc, auth_headers):
    client = _register(mc)
    code = _approve(mc, auth_headers, _authorize(mc, client))["code"][0]
    assert _exchange(mc, _register(mc), code).json()["error"] == "invalid_grant"


def test_unregistered_redirect_uri_is_refused(mc, auth_headers):
    client = _register(mc)
    r = mc.get("/api/mcp-oauth/authorize", params={
        "response_type": "code", "client_id": client["client_id"], "redirect_uri": "https://evil.example/cb",
        "code_challenge": CHALLENGE, "code_challenge_method": "S256",
    })
    assert r.status_code == 400  # shown, never redirected to the unregistered URI


def test_refresh_rotates_both_tokens(mc, auth_headers):
    client, first = _connect(mc, auth_headers)
    r = _refresh(mc, client, first["refresh_token"])
    assert r.status_code == 200, r.text
    second = r.json()
    assert _rpc(mc, second["access_token"], "tools/list").status_code == 200
    assert _rpc(mc, first["access_token"], "tools/list").status_code == 401
    assert _refresh(mc, client, first["refresh_token"]).json()["error"] == "invalid_grant"
    assert len(mc.get("/api/mcp-auth/grants", headers=auth_headers).json()) == 1


def test_access_token_expires_after_an_hour(mc, auth_headers, monkeypatch):
    client, tokens = _connect(mc, auth_headers)
    monkeypatch.setattr("app.services.mcp_tokens.utcnow", lambda: utcnow() + timedelta(minutes=61))
    assert _rpc(mc, tokens["access_token"], "tools/list").status_code == 401
    assert _refresh(mc, client, tokens["refresh_token"]).status_code == 200


def test_revoking_in_settings_ends_access_and_refresh(mc, auth_headers):
    client, tokens = _connect(mc, auth_headers)
    grant_id = mc.get("/api/mcp-auth/grants", headers=auth_headers).json()[0]["id"]
    assert mc.delete(f"/api/mcp-auth/grants/{grant_id}", headers=auth_headers).status_code == 204
    assert _rpc(mc, tokens["access_token"], "tools/list").status_code == 401
    assert _refresh(mc, client, tokens["refresh_token"]).json()["error"] == "invalid_grant"


def test_confidential_client_and_revoke_endpoint(mc, auth_headers):
    client = _register(mc, token_endpoint_auth_method="client_secret_post")
    code = _approve(mc, auth_headers, _authorize(mc, client))["code"][0]
    assert _exchange(mc, client, code).json()["error"] == "invalid_client"  # secret missing
    code = _approve(mc, auth_headers, _authorize(mc, client))["code"][0]
    r = mc.post("/api/mcp-oauth/token", data={
        "grant_type": "authorization_code", "code": code, "redirect_uri": CALLBACK, "code_verifier": VERIFIER,
        "client_id": client["client_id"], "client_secret": client["client_secret"],
    })
    assert r.status_code == 200, r.text
    tokens = r.json()
    r = mc.post("/api/mcp-oauth/revoke", data={
        "token": tokens["refresh_token"], "client_id": client["client_id"], "client_secret": client["client_secret"]})
    assert r.status_code == 200, r.text
    assert _rpc(mc, tokens["access_token"], "tools/list").status_code == 401


def test_registration_is_capped_per_hour(mc, auth_headers, monkeypatch):
    monkeypatch.setattr(mcp_oauth, "REGISTRATIONS_PER_HOUR", 2)
    _register(mc)
    _register(mc)
    r = mc.post("/api/mcp-oauth/register", json={"client_name": "x", "redirect_uris": [CALLBACK]})
    assert r.status_code == 400
