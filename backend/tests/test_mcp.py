"""Claude connector (/api/mcp) with personal tokens: auth, revocation and list_unused_credits."""
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.mcp_server import mcp_lifespan
from app.models.card import Card
from app.models.card_benefit import CardBenefit
from app.models.mcp_audit_log import MCPAuditLog
from app.models.mcp_grant import MCPGrant
from app.models.user import User

state = {"today": date(2026, 12, 8)}
MCP_HEADERS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


@pytest.fixture(autouse=True)
def fixed_today(monkeypatch):
    state["today"] = date(2026, 12, 8)
    monkeypatch.setattr("app.services.benefit_service.get_today", lambda db, user_id=None: state["today"])
    monkeypatch.setattr("app.mcp_server.get_today", lambda db, user_id=None: state["today"])


@pytest.fixture
def mcp_on(monkeypatch):
    monkeypatch.setattr(settings, "mcp_enabled", True)


@pytest.fixture
def mc(monkeypatch, mcp_on):
    """A client whose lifespan runs only the MCP session manager, not the whole app startup."""
    monkeypatch.setattr(app.router, "lifespan_context", lambda _app: mcp_lifespan())
    with TestClient(app) as c:
        yield c


def _token(c, h, **body):
    r = c.post("/api/mcp-auth/personal-tokens", json={"label": "Claude", **body}, headers=h)
    assert r.status_code == 201, r.text
    return r.json()


def _rpc(c, token, method, params=None, path="/api/mcp/"):
    headers = {**MCP_HEADERS, **({"Authorization": f"Bearer {token}"} if token else {})}
    return c.post(path, headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}})


def _list(c, token, **args):
    r = _rpc(c, token, "tools/call", {"name": "list_unused_credits", "arguments": args})
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert not result["isError"], result
    return result["structuredContent"]


def _card(c, h, profile, name="Platinum", benefits=(("Uber Cash", 1500, "monthly", "credit"),)):
    card = c.post("/api/cards", json={
        "profile_id": profile["id"], "card_name": name, "issuer": "Amex", "open_date": "2024-01-15",
        "last_digits": "1234", "notes": "secret note",
    }, headers=h).json()
    for bname, amount, freq, btype in benefits:
        r = c.post(f"/api/cards/{card['id']}/benefits", json={
            "benefit_name": bname, "benefit_amount": amount, "frequency": freq, "benefit_type": btype}, headers=h)
        assert r.status_code in (200, 201), r.text
    return card


def _profile(c, h, name="George"):
    return c.post("/api/profiles", json={"name": name}, headers=h).json()


# ── Off switches ───────────────────────────────────────────────────────────


def test_everything_404s_while_mcp_enabled_is_unset(client, auth_headers):
    assert client.get("/api/auth/mode").json()["mcp_enabled"] is False
    assert client.post("/api/mcp-auth/personal-tokens", json={"label": "x"}, headers=auth_headers).status_code == 404
    assert client.get("/api/mcp-auth/grants", headers=auth_headers).status_code == 404
    assert _rpc(client, "pcmp_x", "tools/list").status_code == 404


def test_open_mode_keeps_it_off(client, mcp_on):
    assert client.post("/api/setup/complete", json={"auth_mode": "open"}).status_code == 200
    assert client.get("/api/auth/mode").json()["mcp_enabled"] is False
    assert client.get("/api/mcp-auth/grants").status_code == 404
    assert _rpc(client, None, "tools/list").status_code == 404


def test_proxy_secret_guards_mcp(mc, auth_headers, monkeypatch):
    token = _token(mc, auth_headers)["token"]
    monkeypatch.setattr(settings, "proxy_secret", "edge-value")
    assert _rpc(mc, token, "tools/list").status_code == 404
    r = mc.post("/api/mcp/", headers={**MCP_HEADERS, "Authorization": f"Bearer {token}", "X-Proxy-Secret": "edge-value"},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert r.status_code == 200


def test_mode_reports_enabled(client, auth_headers, mcp_on):
    assert client.get("/api/auth/mode").json()["mcp_enabled"] is True


# ── Tokens ─────────────────────────────────────────────────────────────────


def test_token_is_shown_once_and_only_its_hash_is_stored(mc, auth_headers, db_session):
    out = _token(mc, auth_headers)
    assert out["token"].startswith("pcmp_") and out["scopes"] == ["credits:read"]
    grant = db_session.get(MCPGrant, out["id"])
    assert grant.token_hash != out["token"] and out["token"] not in grant.token_hash
    assert (grant.expires_at - grant.created_at) == timedelta(days=90)
    listed = mc.get("/api/mcp-auth/grants", headers=auth_headers).json()
    assert [g["id"] for g in listed] == [out["id"]] and "token" not in listed[0]


def test_write_token_carries_both_scopes(mc, auth_headers):
    assert _token(mc, auth_headers, write=True)["scopes"] == ["credits:read", "credits:write"]


def test_profile_ids_must_be_the_users_own(mc, multi_user_headers):
    other = mc.post("/api/admin/users", json={"username": "kid", "password": "kidpass123"}, headers=multi_user_headers)
    assert other.status_code == 201, other.text
    kid_h = {"Authorization": "Bearer " + mc.post("/api/auth/login", json={"username": "kid", "password": "kidpass123"}).json()["access_token"]}
    kid_profile = _profile(mc, kid_h, "Kid")
    r = mc.post("/api/mcp-auth/personal-tokens", json={"label": "x", "profile_ids": [kid_profile["id"]]}, headers=multi_user_headers)
    assert r.status_code == 400


def test_app_startup_runs_the_mcp_session_manager(monkeypatch, mcp_on, setup_complete):
    # Value: protects=production startup wires the MCP session manager; fails_when=main.lifespan stops
    # entering mcp_lifespan so /api/mcp answers 503; why_new=mc swaps the lifespan out; seam=none;
    # no_claim=Vercel cold starts (migrations and the app's own DB session are stubbed to the test DB)
    from tests.conftest import TEST_PASSWORD, TestingSessionLocal

    monkeypatch.setattr("app.main._run_alembic_migrations", lambda: None)
    monkeypatch.setattr("app.main.SessionLocal", TestingSessionLocal)
    monkeypatch.setattr(settings, "secret_key", settings.secret_key)  # startup may replace it; restore after
    with TestClient(app) as c:
        login = c.post("/api/auth/login", json={"password": TEST_PASSWORD}).json()
        issued = _token(c, {"Authorization": f"Bearer {login['access_token']}"})["token"]
        assert _rpc(c, issued, "tools/list").status_code == 200


def test_mcp_without_a_running_app_is_503(client, mcp_on, auth_headers):
    # Value: protects=a clean 503 instead of a crash when the SDK app is not running; fails_when=the
    # _inner None guard is removed; why_new=no test reached it; seam=none; no_claim=hosted runtimes
    token = _token(client, auth_headers)["token"]
    r = _rpc(client, token, "tools/list")
    assert r.status_code == 503
    assert r.json()["detail"] == "MCP is not running"


def test_tools_list_and_both_paths(mc, auth_headers):
    token = _token(mc, auth_headers)["token"]
    for path in ("/api/mcp", "/api/mcp/"):
        r = _rpc(mc, token, "tools/list", path=path)
        assert r.status_code == 200, (path, r.text)
        tools = r.json()["result"]["tools"]
        assert sorted(t["name"] for t in tools) == ["list_unused_credits", "record_credit_usage"]
        hints = {t["name"]: t["annotations"]["readOnlyHint"] for t in tools}
        assert hints == {"list_unused_credits": True, "record_credit_usage": False}


def test_mcp_routes_take_post_delete_and_refuse_get(mc):
    # Value: protects=POST and DELETE reach the MCP app on both paths, and GET is refused at once
    # instead of opening an idle event stream that holds a Vercel function for minutes;
    # fails_when=the methods list drops POST or DELETE, or takes GET back
    for path in ("/api/mcp", "/api/mcp/"):
        for method in ("POST", "DELETE"):
            assert mc.request(method, path).status_code != 405, (method, path)
        for method in ("GET", "PUT"):
            r = mc.request(method, path)
            assert r.status_code == 405, (method, path)
            assert "GET" not in r.headers["allow"]


@pytest.mark.parametrize("token", [None, "pcmp_unknown", "not-a-token"])
def test_missing_or_unknown_token_is_401(mc, auth_headers, token):
    r = _rpc(mc, token, "tools/list")
    assert r.status_code == 401
    assert r.headers["www-authenticate"] == (
        'Bearer error="invalid_token", resource_metadata="http://testserver/.well-known/oauth-protected-resource/api/mcp"'
    )
    if token:
        assert token not in r.text  # a refused token is never echoed back


def test_session_jwt_is_refused_at_mcp(mc, auth_headers):
    jwt = auth_headers["Authorization"].split()[1]
    assert _rpc(mc, jwt, "tools/list").status_code == 401


def test_mcp_token_is_refused_by_rest_routes(mc, auth_headers):
    token = _token(mc, auth_headers)["token"]
    mc.cookies.clear()
    assert mc.get("/api/benefits", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_revoked_and_expired_tokens_are_401(mc, auth_headers, db_session):
    revoked, expired = _token(mc, auth_headers), _token(mc, auth_headers)
    assert mc.delete(f"/api/mcp-auth/grants/{revoked['id']}", headers=auth_headers).status_code == 204
    db_session.get(MCPGrant, expired["id"]).expires_at = datetime(2020, 1, 1)
    db_session.commit()
    assert _rpc(mc, revoked["token"], "tools/list").status_code == 401
    assert _rpc(mc, expired["token"], "tools/list").status_code == 401
    assert [g["id"] for g in mc.get("/api/mcp-auth/grants", headers=auth_headers).json()] == [expired["id"]]
    # Value: protects=revoke answers 404 for an already-revoked or unknown grant; fails_when=the revoked_at
    # guard is dropped and a second revoke rewrites revoked_at; why_new=only the first revoke was tested;
    # seam=none; no_claim=none beyond protects
    assert mc.delete(f"/api/mcp-auth/grants/{revoked['id']}", headers=auth_headers).status_code == 404
    assert mc.delete("/api/mcp-auth/grants/999999", headers=auth_headers).status_code == 404


def test_cannot_revoke_someone_elses_grant(mc, multi_user_headers):
    mc.post("/api/admin/users", json={"username": "kid", "password": "kidpass123"}, headers=multi_user_headers)
    kid_h = {"Authorization": "Bearer " + mc.post("/api/auth/login", json={"username": "kid", "password": "kidpass123"}).json()["access_token"]}
    grant = _token(mc, multi_user_headers)
    assert mc.delete(f"/api/mcp-auth/grants/{grant['id']}", headers=kid_h).status_code == 404
    # Value: protects=the grants list shows only the caller's own grants; fails_when=list_grants drops its
    # user_id filter and leaks other users' labels; why_new=no test listed grants as a second user;
    # seam=none; no_claim=none beyond protects
    assert mc.get("/api/mcp-auth/grants", headers=kid_h).json() == []
    assert _rpc(mc, grant["token"], "tools/list").status_code == 200


def test_password_change_revokes_older_tokens(mc, multi_user_headers):
    token = _token(mc, multi_user_headers)["token"]
    r = mc.put("/api/users/me/password", json={"current_password": "adminpass", "new_password": "newpass123"}, headers=multi_user_headers)
    assert r.status_code == 200, r.text
    assert _rpc(mc, token, "tools/list").status_code == 401


def test_auth_mode_change_revokes_tokens(mc, auth_headers):
    token = _token(mc, auth_headers)["token"]
    r = mc.post("/api/admin/auth/upgrade", json={"target_mode": "multi_user", "admin_password": "adminpass123"}, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert _rpc(mc, token, "tools/list").status_code == 401


def test_deactivated_user_is_refused(mc, auth_headers, db_session):
    token = _token(mc, auth_headers)["token"]
    db_session.query(User).update({"is_active": False})
    db_session.commit()
    assert _rpc(mc, token, "tools/list").status_code == 401


def test_last_used_is_recorded(mc, auth_headers, db_session):
    grant = _token(mc, auth_headers)
    assert _rpc(mc, grant["token"], "tools/list").status_code == 200
    db_session.expire_all()
    assert db_session.get(MCPGrant, grant["id"]).last_used_at is not None


# ── list_unused_credits ────────────────────────────────────────────────────


def test_lists_credits_with_exact_keys_and_no_private_fields(mc, auth_headers):
    _card(mc, auth_headers, _profile(mc, auth_headers))
    token = _token(mc, auth_headers)["token"]
    out = _list(mc, token)
    assert out["today"] == "2026-12-08"
    assert len(out["credits"]) == 1
    credit = out["credits"][0]
    assert set(credit) == {
        "benefit_id", "card_id", "card_name", "issuer", "profile_id", "profile_name", "benefit_name",
        "frequency", "amount_cents", "used_cents", "remaining_cents", "period_start", "period_end",
        "days_until_reset", "bank_synced",
    }
    assert (credit["remaining_cents"], credit["period_end"], credit["days_until_reset"]) == (1500, "2026-12-31", 24)
    assert credit["bank_synced"] is False
    raw = _rpc(mc, token, "tools/call", {"name": "list_unused_credits", "arguments": {}}).text
    assert "1234" not in raw and "secret note" not in raw


def test_filters_thresholds_fully_used_retired_and_closed(mc, auth_headers, db_session):
    p = _profile(mc, auth_headers)
    card = _card(mc, auth_headers, p, benefits=(
        ("Uber Cash", 1500, "monthly", "credit"),
        ("Used up", 1000, "monthly", "credit"),
        ("Spend 5k", 500000, "annual", "spend_threshold"),
        ("Retired", 1000, "monthly", "credit"),
    ))
    closed = _card(mc, auth_headers, p, name="Closed card")
    # Over-used on purpose: remaining_cents must floor at 0, never go negative.
    db_session.query(CardBenefit).filter_by(benefit_name="Used up").update({"amount_used": 1200})
    db_session.query(CardBenefit).filter_by(benefit_name="Retired").update({"retired": True})
    db_session.get(Card, closed["id"]).status = "closed"
    db_session.commit()
    token = _token(mc, auth_headers)["token"]
    assert [c["benefit_name"] for c in _list(mc, token)["credits"]] == ["Uber Cash"]
    # Value: protects=remaining_cents is never negative when usage exceeds the amount; fails_when=the max(..., 0)
    # floor is removed; why_new=no test over-used a credit; seam=none; no_claim=none beyond protects
    full = {c["benefit_name"]: c["remaining_cents"] for c in _list(mc, token, include_fully_used=True)["credits"]}
    assert full == {"Uber Cash": 1500, "Used up": 0}
    assert card["id"]


def test_sorts_by_reset_then_remaining_and_filters_within_days(mc, auth_headers):
    state["today"] = date(2026, 11, 8)  # monthly resets Nov 30, annual Dec 31
    p = _profile(mc, auth_headers)
    _card(mc, auth_headers, p, benefits=(
        ("Annual", 30000, "annual", "credit"),
        ("Small monthly", 1000, "monthly", "credit"),
        ("Big monthly", 5000, "monthly", "credit"),
    ))
    token = _token(mc, auth_headers)["token"]
    assert [c["benefit_name"] for c in _list(mc, token)["credits"]] == ["Big monthly", "Small monthly", "Annual"]
    assert [c["benefit_name"] for c in _list(mc, token, within_days=30)["credits"]] == ["Big monthly", "Small monthly"]


@pytest.mark.parametrize("within_days", [0, 401])
def test_within_days_out_of_range_is_a_tool_error(mc, auth_headers, within_days):
    # Value: protects=the tool refuses within_days outside 1..400 instead of listing; fails_when=the Field
    # ge/le bounds are dropped; why_new=only valid values were tested; seam=none; no_claim=how a client shows it
    token = _token(mc, auth_headers)["token"]
    r = _rpc(mc, token, "tools/call", {"name": "list_unused_credits", "arguments": {"within_days": within_days}})
    assert r.status_code == 200, r.text
    assert r.json()["result"]["isError"] is True


def test_only_profiles_the_token_covers(mc, auth_headers):
    mine, family = _profile(mc, auth_headers, "George"), _profile(mc, auth_headers, "Family")
    _card(mc, auth_headers, mine)
    _card(mc, auth_headers, family, name="Family card")
    narrow = _token(mc, auth_headers, profile_ids=[mine["id"]])["token"]
    assert {c["profile_name"] for c in _list(mc, narrow)["credits"]} == {"George"}
    assert _list(mc, narrow, profile_id=family["id"])["credits"] == []
    wide = _token(mc, auth_headers)["token"]
    assert {c["profile_name"] for c in _list(mc, wide)["credits"]} == {"George", "Family"}


def test_other_users_credits_never_show(mc, multi_user_headers):
    mc.post("/api/admin/users", json={"username": "kid", "password": "kidpass123"}, headers=multi_user_headers)
    kid_h = {"Authorization": "Bearer " + mc.post("/api/auth/login", json={"username": "kid", "password": "kidpass123"}).json()["access_token"]}
    _card(mc, kid_h, _profile(mc, kid_h, "Kid"))
    token = _token(mc, multi_user_headers)["token"]
    assert _list(mc, token)["credits"] == []


def test_bank_synced_only_on_linked_cards(mc, auth_headers, db_session):
    p = _profile(mc, auth_headers)
    linked = _card(mc, auth_headers, p, name="Linked")
    _card(mc, auth_headers, p, name="Manual")
    db_session.get(Card, linked["id"]).plaid_account_id = "acc-1"
    db_session.commit()
    flags = {c["card_name"]: c["bank_synced"] for c in _list(mc, _token(mc, auth_headers)["token"])["credits"]}
    assert flags == {"Linked": True, "Manual": False}


def test_a_lapsed_period_rolls_over(mc, auth_headers, db_session):
    _card(mc, auth_headers, _profile(mc, auth_headers))
    db_session.query(CardBenefit).update({"amount_used": 1500})
    db_session.commit()
    token = _token(mc, auth_headers)["token"]
    assert _list(mc, token)["credits"] == []
    state["today"] = date(2027, 1, 3)
    credit = _list(mc, token)["credits"][0]
    assert (credit["period_start"], credit["used_cents"]) == ("2027-01-01", 0)


# ── record_credit_usage ────────────────────────────────────────────────────


def _record(c, token, **args):
    r = _rpc(c, token, "tools/call", {"name": "record_credit_usage", "arguments": args})
    assert r.status_code == 200, r.text
    return r.json()["result"]


def _ok(c, token, **args):
    result = _record(c, token, **args)
    assert not result["isError"], result
    return result["structuredContent"]


def _refused(c, token, message, **args):
    result = _record(c, token, **args)
    assert result["isError"] is True, result
    assert message in result["content"][0]["text"], result
    return result


def _write_setup(c, h, **card_kw):
    card = _card(c, h, _profile(c, h), **card_kw)
    token = _token(c, h, write=True)["token"]
    credit = _list(c, token)["credits"][0]
    return card, token, credit


def _outcomes(db):
    db.expire_all()
    return [r.outcome for r in db.query(MCPAuditLog).order_by(MCPAuditLog.id)]


def test_record_adds_and_a_negative_amount_corrects(mc, auth_headers, db_session):
    _, token, credit = _write_setup(mc, auth_headers)
    out = _ok(mc, token, benefit_id=credit["benefit_id"], amount_cents=1000, expected_period_start=credit["period_start"])
    assert (out["used_cents"], out["remaining_cents"], out["replayed"], out["warning"]) == (1000, 500, False, None)
    assert (out["period_start"], out["period_end"]) == ("2026-12-01", "2026-12-31")
    assert _ok(mc, token, benefit_id=credit["benefit_id"], amount_cents=-400)["used_cents"] == 600
    assert db_session.get(CardBenefit, credit["benefit_id"]).amount_used == 600
    log = db_session.get(MCPAuditLog, out["audit_id"])
    assert (log.before_cents, log.after_cents, log.benefit_name, log.client_name) == (0, 1000, "Uber Cash", "Claude")
    assert _outcomes(db_session) == ["ok", "ok"]


def test_read_only_token_cannot_record(mc, auth_headers, db_session):
    _card(mc, auth_headers, _profile(mc, auth_headers))
    token = _token(mc, auth_headers)["token"]
    credit = _list(mc, token)["credits"][0]
    _refused(mc, token, "may only read", benefit_id=credit["benefit_id"], amount_cents=100)
    assert db_session.get(CardBenefit, credit["benefit_id"]).amount_used == 0


@pytest.mark.parametrize("amount, message, outcome", [
    (1600, "That would use $16.00 of a $15.00 credit", "over_amount"),
    (-1, "below $0", "below_zero"),
])
def test_record_refuses_out_of_range_totals_and_logs_them(mc, auth_headers, db_session, amount, message, outcome):
    _, token, credit = _write_setup(mc, auth_headers)
    _refused(mc, token, message, benefit_id=credit["benefit_id"], amount_cents=amount)
    assert db_session.get(CardBenefit, credit["benefit_id"]).amount_used == 0
    # The refused attempt survives the rollback, in its own transaction.
    assert _outcomes(db_session) == [outcome]


def test_record_refuses_a_spend_threshold(mc, auth_headers, db_session):
    card = _card(mc, auth_headers, _profile(mc, auth_headers), benefits=(("Spend $4k", 400000, "annual", "spend_threshold"),))
    token = _token(mc, auth_headers, write=True)["token"]
    bid = db_session.query(CardBenefit.id).filter(CardBenefit.card_id == card["id"]).scalar()
    _refused(mc, token, "spend threshold", benefit_id=bid, amount_cents=100)
    assert _outcomes(db_session) == ["not_a_credit"]


def test_record_refuses_credits_outside_the_grant(mc, multi_user_headers, db_session):
    mc.post("/api/admin/users", json={"username": "kid", "password": "kidpass123"}, headers=multi_user_headers)
    kid_h = {"Authorization": "Bearer " + mc.post("/api/auth/login", json={"username": "kid", "password": "kidpass123"}).json()["access_token"]}
    kid_card = _card(mc, kid_h, _profile(mc, kid_h, "Kid"))
    mine, family = _profile(mc, multi_user_headers, "Me"), _profile(mc, multi_user_headers, "Family")
    _card(mc, multi_user_headers, mine)
    family_card = _card(mc, multi_user_headers, family, name="Family card")
    token = _token(mc, multi_user_headers, write=True, profile_ids=[mine["id"]])["token"]
    ids = {cid: db_session.query(CardBenefit.id).filter(CardBenefit.card_id == cid).scalar()
           for cid in (kid_card["id"], family_card["id"])}
    for bid in [*ids.values(), 999999]:
        _refused(mc, token, "No such credit.", benefit_id=bid, amount_cents=100)
    assert all(db_session.get(CardBenefit, bid).amount_used == 0 for bid in ids.values())
    db_session.expire_all()
    logs = db_session.query(MCPAuditLog).all()
    assert [r.outcome for r in logs] == ["not_found"] * 3 and {r.benefit_id for r in logs} == {None}


def test_record_refuses_a_stale_period(mc, auth_headers, db_session):
    _, token, credit = _write_setup(mc, auth_headers)
    state["today"] = date(2027, 1, 3)  # the period rolled over between list and record
    _refused(mc, token, "This credit reset on 2027-01-01",
             benefit_id=credit["benefit_id"], amount_cents=500, expected_period_start=credit["period_start"])
    assert _outcomes(db_session) == ["stale_period"]
    now = _list(mc, token)["credits"][0]  # nothing landed in the new period
    assert (now["period_start"], now["used_cents"]) == ("2027-01-01", 0)


def test_idempotent_replay_adds_once(mc, auth_headers, db_session):
    _, token, credit = _write_setup(mc, auth_headers)
    first = _ok(mc, token, benefit_id=credit["benefit_id"], amount_cents=700, idempotency_key="k1")
    again = _ok(mc, token, benefit_id=credit["benefit_id"], amount_cents=700, idempotency_key="k1")
    assert (again["replayed"], again["audit_id"], again["used_cents"]) == (True, first["audit_id"], 700)
    assert db_session.get(CardBenefit, credit["benefit_id"]).amount_used == 700
    assert _outcomes(db_session) == ["ok"]


def test_the_21st_write_of_the_day_is_refused(mc, auth_headers, db_session):
    _, token, credit = _write_setup(mc, auth_headers)
    for _ in range(19):
        _ok(mc, token, benefit_id=credit["benefit_id"], amount_cents=1)
    _refused(mc, token, "below $0", benefit_id=credit["benefit_id"], amount_cents=-100)  # refused calls count too
    _refused(mc, token, "Write limit for today reached.", benefit_id=credit["benefit_id"], amount_cents=1)
    assert db_session.get(CardBenefit, credit["benefit_id"]).amount_used == 19
    state["today"] = date(2026, 12, 9)  # a new local day resets the count
    assert _ok(mc, token, benefit_id=credit["benefit_id"], amount_cents=1)["used_cents"] == 20


def test_record_on_a_bank_linked_card_warns(mc, auth_headers, db_session):
    card, token, credit = _write_setup(mc, auth_headers)
    db_session.get(Card, card["id"]).plaid_account_id = "acc-1"
    db_session.commit()
    assert "bank sync" in _ok(mc, token, benefit_id=credit["benefit_id"], amount_cents=100)["warning"]


def test_grants_list_shows_recent_writes(mc, auth_headers):
    _, token, credit = _write_setup(mc, auth_headers)
    for cents in (100, 200):
        _ok(mc, token, benefit_id=credit["benefit_id"], amount_cents=cents)
    _refused(mc, token, "of a $15.00 credit", benefit_id=credit["benefit_id"], amount_cents=5000)
    grant = mc.get("/api/mcp-auth/grants", headers=auth_headers).json()[0]
    assert grant["writes_7d"] == 2
    assert [(w["benefit_name"], w["delta_cents"]) for w in grant["recent_writes"]] == [("Uber Cash", 200), ("Uber Cash", 100)]


def test_add_usage_uses_the_stored_amount_not_a_stale_copy(mc, auth_headers, db_session):
    # Value: protects=no lost update when a write lands between another session's read and its add;
    # fails_when=add_usage goes back to amount_used += delta on the loaded object; why_new=the connector
    # writes beside page edits and bank sync; seam=two sessions; no_claim=true parallel threads
    from app.services.benefit_service import add_usage
    from tests.conftest import TestingSessionLocal

    _, token, credit = _write_setup(mc, auth_headers)
    stale = db_session.get(CardBenefit, credit["benefit_id"])
    assert stale.amount_used == 0  # loaded before the other write
    other = TestingSessionLocal()
    try:
        b = other.get(CardBenefit, credit["benefit_id"])
        add_usage(other, b, other.get(Card, b.card_id), 500, None)
        other.commit()
    finally:
        other.close()
    before, after, _ = add_usage(db_session, stale, db_session.get(Card, stale.card_id), 500, None)
    db_session.commit()
    assert (before, after) == (500, 1000)


def test_bank_credit_after_a_connector_write_keeps_both(mc, auth_headers, db_session):
    # Value: protects=apply_credit reads the stored amount before adding; fails_when=the refresh in
    # apply_credit is removed and it adds to a stale copy; why_new=apply_credit used read-modify-write;
    # seam=two sessions; no_claim=Postgres row-lock timing
    from app.models.plaid import PlaidTransaction
    from app.services.plaid_sync import apply_credit

    _, token, credit = _write_setup(mc, auth_headers)
    stale = db_session.get(CardBenefit, credit["benefit_id"])
    assert stale.amount_used == 0
    _ok(mc, token, benefit_id=credit["benefit_id"], amount_cents=500)
    row = PlaidTransaction(amount=300, posted_date=date(2026, 12, 5))
    apply_credit(row, stale, db_session.get(Card, stale.card_id), date(2026, 12, 8))
    assert (row.applied_amount, stale.amount_used) == (300, 800)
