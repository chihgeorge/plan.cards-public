"""Plaid connect/import routes with Plaid itself faked at plaid_service._post."""
import secrets

import httpx
import pytest

from app.config import settings
from app.models.plaid import PlaidItem
from app.services import plaid_service

PLAID_ACCESS = "plaid-access-value-" + secrets.token_hex(8)

ACCOUNTS = [
    {"account_id": "acc-csp", "type": "credit", "name": "Sapphire Preferred", "official_name": None,
     "mask": "1111", "balances": {"limit": 15000.0}},
    {"account_id": "acc-own", "type": "credit", "name": "Some Card", "official_name": None,
     "mask": "2222", "balances": {"limit": None}},
    {"account_id": "acc-odd", "type": "credit", "name": "Zzqx Wwvv", "official_name": None,
     "mask": "3333", "balances": {}},
    {"account_id": "acc-chk", "type": "depository", "name": "Checking", "mask": "4444", "balances": {}},
]


@pytest.fixture
def plaid_keys(monkeypatch):
    monkeypatch.setattr(settings, "plaid_client_id", secrets.token_hex(8))
    monkeypatch.setattr(settings, "plaid_secret", secrets.token_hex(8))
    monkeypatch.setattr(settings, "plaid_env", "sandbox")


@pytest.fixture
def fake_plaid(monkeypatch, plaid_keys):
    calls = []
    state = {"accounts_error": None, "remove_error": None, "removed": 0}

    def _post(path, body):
        calls.append(path)
        if path == "/link/token/create":
            assert body["transactions"] == {"days_requested": 730}
            return {"link_token": "link-sandbox-1"}
        if path == "/item/public_token/exchange":
            return {"access_token": PLAID_ACCESS, "item_id": "item-" + body["public_token"]}
        if path == "/accounts/get":
            assert body["access_token"] == PLAID_ACCESS
            if state["accounts_error"]:
                raise plaid_service.PlaidError(state["accounts_error"])
            return {"accounts": ACCOUNTS}
        if path == "/item/remove":
            assert body["access_token"] == PLAID_ACCESS
            if state["remove_error"]:
                raise plaid_service.PlaidError(state["remove_error"])
            state["removed"] += 1
            return {}
        raise AssertionError(f"unexpected Plaid call {path}")

    monkeypatch.setattr(plaid_service, "_post", _post)
    return {"calls": calls, "state": state}


def _profile(client, headers):
    r = client.post("/api/profiles", json={"name": "George"}, headers=headers)
    assert r.status_code == 201
    return r.json()["id"]


def _connect(client, headers, profile_id, public_token="pub-1"):
    r = client.post("/api/plaid/exchange", headers=headers, json={
        "profile_id": profile_id, "public_token": public_token, "institution_name": "Chase",
    })
    assert r.status_code == 201, r.text
    return r.json()


ROUTES = [
    ("post", "/api/plaid/link-token", {"profile_id": 1}),
    ("post", "/api/plaid/exchange", {"profile_id": 1, "public_token": "pub-1"}),
    ("get", "/api/plaid/items", None),
    ("get", "/api/plaid/items/1/accounts", None),
    ("post", "/api/plaid/items/1/import", {"accounts": [{"account_id": "a", "action": "link", "card_id": 1}]}),
]


def _call(client, method, path, body, headers=None):
    return getattr(client, method)(path, headers=headers or {}, **({"json": body} if body else {}))


def test_open_mode_turns_bank_sync_off_even_with_keys(client, fake_plaid):
    """Design D11: in open mode anyone reaching the server is the admin."""
    client.post("/api/setup/complete", json={"auth_mode": "open"})
    mode = client.get("/api/auth/mode").json()
    assert mode["plaid_enabled"] is False
    assert mode["plaid_needs_sign_in"] is True  # Settings explains why
    for method, path, body in ROUTES:
        assert _call(client, method, path, body).status_code == 404, path
    assert fake_plaid["calls"] == []


def test_routes_404_without_keys_and_enabled_with_them(client, auth_headers, monkeypatch):
    assert client.get("/api/auth/mode").json()["plaid_enabled"] is False
    for method, path, body in ROUTES:
        assert _call(client, method, path, body, auth_headers).status_code == 404, path
    monkeypatch.setattr(settings, "plaid_client_id", "id")
    monkeypatch.setattr(settings, "plaid_secret", "value")
    monkeypatch.setattr(settings, "plaid_env", "development")  # not a supported environment
    assert client.get("/api/auth/mode").json()["plaid_enabled"] is False
    monkeypatch.setattr(settings, "plaid_env", "sandbox")
    mode = client.get("/api/auth/mode").json()
    assert mode["plaid_enabled"] is True
    assert mode["plaid_needs_sign_in"] is False


def test_non_admin_is_refused(client, multi_user_headers, fake_plaid):
    client.post("/api/auth/register", json={"username": "guest", "password": "guestpass1"})
    r = client.post("/api/auth/login", json={"username": "guest", "password": "guestpass1"})
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    for method, path, body in ROUTES:
        assert _call(client, method, path, body, headers).status_code == 403, path
    assert fake_plaid["calls"] == []


def test_exchange_encrypts_token_and_suggests_matches(client, auth_headers, fake_plaid, db_session):
    pid = _profile(client, auth_headers)
    own = client.post("/api/cards", headers=auth_headers, json={
        "profile_id": pid, "card_name": "My Card", "issuer": "Chase", "last_digits": "2222",
    }).json()

    r = client.post("/api/plaid/link-token", headers=auth_headers, json={"profile_id": pid})
    assert r.json() == {"link_token": "link-sandbox-1"}

    r = client.post("/api/plaid/exchange", headers=auth_headers, json={
        "profile_id": pid, "public_token": "pub-1", "institution_name": "Chase",
    })
    assert r.status_code == 201
    assert PLAID_ACCESS not in r.text
    body = r.json()
    rows = {a["account_id"]: a for a in body["accounts"]}
    assert set(rows) == {"acc-csp", "acc-own", "acc-odd"}  # depository account dropped
    assert rows["acc-csp"]["suggestion"] == {
        "kind": "template", "card_id": None, "template_id": "chase/sapphire_preferred",
        "name": "Chase Sapphire Preferred",
    }
    assert rows["acc-csp"]["credit_limit"] == 15000
    assert rows["acc-own"]["suggestion"]["kind"] == "existing"
    assert rows["acc-own"]["suggestion"]["card_id"] == own["id"]
    assert rows["acc-odd"]["suggestion"] is None

    item = db_session.get(PlaidItem, body["item"]["id"])
    assert PLAID_ACCESS.encode() not in item.access_token_enc
    assert plaid_service.access_token_for(item) == PLAID_ACCESS
    assert PLAID_ACCESS not in client.get("/api/plaid/items", headers=auth_headers).text

    r = client.post("/api/plaid/exchange", headers=auth_headers, json={"profile_id": pid, "public_token": "pub-1"})
    assert r.status_code == 409  # same Plaid item twice


def test_exchange_rejects_someone_elses_profile(client, multi_user_headers, fake_plaid):
    client.post("/api/auth/register", json={"username": "guest", "password": "guestpass1"})
    r = client.post("/api/auth/login", json={"username": "guest", "password": "guestpass1"})
    other = _profile(client, {"Authorization": f"Bearer {r.json()['access_token']}"})
    r = client.post("/api/plaid/exchange", headers=multi_user_headers, json={"profile_id": other, "public_token": "p"})
    assert r.status_code == 404
    assert fake_plaid["calls"] == []


def test_import_creates_and_links_cards_without_syncing(client, auth_headers, fake_plaid):
    pid = _profile(client, auth_headers)
    own = client.post("/api/cards", headers=auth_headers, json={
        "profile_id": pid, "card_name": "My Card", "issuer": "Chase", "last_digits": "2222",
    }).json()
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    url = f"/api/plaid/items/{item_id}/import"

    r = client.post(url, headers=auth_headers, json={"accounts": [
        {"account_id": "acc-csp", "action": "create", "template_id": "chase/sapphire_preferred",
         "open_date": "2025-01-15"},
        {"account_id": "acc-own", "action": "link", "card_id": own["id"]},
        {"account_id": "acc-odd", "action": "create", "open_date": "2025-02-01"},
    ]})
    assert r.status_code == 200, r.text
    ids = {row["account_id"]: row["card_id"] for row in r.json()}
    assert ids["acc-own"] == own["id"]

    csp = client.get(f"/api/cards/{ids['acc-csp']}", headers=auth_headers).json()
    assert (csp["card_name"], csp["issuer"], csp["template_id"]) == (
        "Chase Sapphire Preferred", "Chase", "chase/sapphire_preferred")
    assert csp["last_digits"] == "1111" and csp["credit_limit"] == 15000
    assert csp["annual_fee"] == 95
    odd = client.get(f"/api/cards/{ids['acc-odd']}", headers=auth_headers).json()
    assert (odd["card_name"], odd["issuer"], odd["template_id"]) == ("Zzqx Wwvv", "Chase", None)

    # D10: no transaction pull in the import request.
    assert "/transactions/sync" not in fake_plaid["calls"]

    # D5: the account list for an existing connection shows the links.
    rows = client.get(f"/api/plaid/items/{item_id}/accounts", headers=auth_headers).json()["accounts"]
    assert {a["account_id"]: a["linked_card_id"] for a in rows} == ids
    assert all(a["suggestion"] is None for a in rows)

    r = client.post(url, headers=auth_headers, json={"accounts": [
        {"account_id": "acc-own", "action": "link", "card_id": own["id"]}]})
    assert r.status_code == 409


def test_import_leaves_a_blank_open_date_for_the_sync_to_estimate(client, auth_headers, fake_plaid):
    pid = _profile(client, auth_headers)
    item = _connect(client, auth_headers, pid)["item"]
    r = client.post(f"/api/plaid/items/{item['id']}/import", headers=auth_headers, json={"accounts": [
        {"account_id": "acc-csp", "action": "create", "open_date": "2025-01-15"},
        {"account_id": "acc-odd", "action": "create"},
    ]})
    assert r.status_code == 200, r.text
    ids = {row["account_id"]: row["card_id"] for row in r.json()}
    typed = client.get(f"/api/cards/{ids['acc-csp']}", headers=auth_headers).json()
    assert (typed["open_date"], typed["open_date_estimated"]) == ("2025-01-15", False)
    blank = client.get(f"/api/cards/{ids['acc-odd']}", headers=auth_headers).json()
    assert (blank["open_date"], blank["open_date_estimated"]) == (None, False)
    # Plaid holds only a few weeks right after Link: no estimate here.
    assert "/transactions/get" not in fake_plaid["calls"]


# Value (link rows, added by the coverage audit): protects=a link row only targets a live,
# unlinked card in the item's own profile, and one card takes one account; fails_when=the
# profile, deleted_at, plaid_account_id or duplicate-card check is dropped; why_new=only an
# unknown card id was tested; seam=none; no_claim=Plaid acceptance (Plaid faked at _post)
def test_import_validates_every_row_before_writing(client, auth_headers, fake_plaid, db_session):
    from app.models.card import Card

    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    url = f"/api/plaid/items/{item_id}/import"

    def card(profile_id, name):
        r = client.post("/api/cards", headers=auth_headers, json={
            "profile_id": profile_id, "card_name": name, "issuer": "Chase"})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    other = client.post("/api/profiles", json={"name": "Other"}, headers=auth_headers).json()["id"]
    other_profile_card = card(other, "Other profile")
    deleted_card = card(pid, "Deleted")
    assert client.delete(f"/api/cards/{deleted_card}", headers=auth_headers).status_code == 204
    linked_elsewhere = card(pid, "Linked elsewhere")
    db_session.get(Card, linked_elsewhere).plaid_account_id = "acct-from-another-item"
    db_session.commit()
    free_card = card(pid, "Free")
    before = client.get(f"/api/cards?profile_id={pid}", headers=auth_headers).json()

    good = {"account_id": "acc-csp", "action": "create", "open_date": "2025-01-15"}
    bad_rows = [
        ({"account_id": "acc-chk", "action": "create", "open_date": "2025-01-15"}, 400),  # not a credit account
        ({"account_id": "nope", "action": "create", "open_date": "2025-01-15"}, 400),
        ({"account_id": "acc-odd", "action": "create", "open_date": "2025-01-15", "template_id": "x/y"}, 400),
        ({"account_id": "acc-odd", "action": "link", "card_id": 999}, 404),
        ({"account_id": "acc-odd", "action": "link", "card_id": other_profile_card}, 404),
        ({"account_id": "acc-odd", "action": "link", "card_id": deleted_card}, 404),
        ({"account_id": "acc-odd", "action": "link", "card_id": linked_elsewhere}, 409),
        (good, 400),  # duplicate account
    ]
    for bad, code in bad_rows:
        r = client.post(url, headers=auth_headers, json={"accounts": [good, bad]})
        assert r.status_code == code, (bad, r.text)
    r = client.post(url, headers=auth_headers, json={"accounts": [
        {"account_id": "acc-csp", "action": "link", "card_id": free_card},
        {"account_id": "acc-odd", "action": "link", "card_id": free_card},
    ]})
    assert r.status_code == 400, r.text  # one card, two accounts
    assert client.get(f"/api/cards?profile_id={pid}", headers=auth_headers).json() == before
    rows = client.get(f"/api/plaid/items/{item_id}/accounts", headers=auth_headers).json()["accounts"]
    assert all(a["linked_card_id"] is None for a in rows)


def test_login_required_marks_the_item(client, auth_headers, fake_plaid):
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    fake_plaid["state"]["accounts_error"] = "ITEM_LOGIN_REQUIRED"
    assert client.get(f"/api/plaid/items/{item_id}/accounts", headers=auth_headers).status_code == 409
    assert client.get("/api/plaid/items", headers=auth_headers).json()[0]["status"] == "login_required"


def test_plaid_errors_carry_only_the_code(monkeypatch, plaid_keys):
    seen = {}

    def fake_post(url, json, timeout):
        seen["url"] = url
        return httpx.Response(400, json={"error_code": "INVALID_FIELD", "error_type": "INVALID_REQUEST",
                                         "error_message": json["access_token"]})

    monkeypatch.setattr(plaid_service.httpx, "post", fake_post)
    with pytest.raises(plaid_service.PlaidError) as exc:
        plaid_service._post("/accounts/get", {"access_token": PLAID_ACCESS})
    assert seen["url"] == "https://sandbox.plaid.com/accounts/get"
    assert exc.value.error_code == "INVALID_FIELD"
    assert PLAID_ACCESS not in str(exc.value) and settings.plaid_secret not in str(exc.value)


# Generated by the /gstack-ship coverage audit.
# Value: protects=exchange keeps the saved connection when /accounts/get fails, so a retry
# needs no new Plaid Item; non-login errors are a 502; fails_when=the commit moves after
# /accounts/get or the error is mapped to login_required; why_new=only ITEM_LOGIN_REQUIRED
# was tested, on an existing item; seam=none; no_claim=Plaid acceptance (Plaid faked at _post)
def test_exchange_keeps_the_connection_when_accounts_fail(client, auth_headers, fake_plaid):
    pid = _profile(client, auth_headers)
    fake_plaid["state"]["accounts_error"] = "INTERNAL_SERVER_ERROR"
    r = client.post("/api/plaid/exchange", headers=auth_headers, json={
        "profile_id": pid, "public_token": "pub-1", "institution_name": "Chase",
    })
    assert r.status_code == 502, r.text
    assert "INTERNAL_SERVER_ERROR" in r.json()["detail"]

    items = client.get("/api/plaid/items", headers=auth_headers).json()
    assert [i["status"] for i in items] == ["ok"]
    fake_plaid["state"]["accounts_error"] = None
    r = client.get(f"/api/plaid/items/{items[0]['id']}/accounts", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert len(r.json()["accounts"]) == 3
    assert fake_plaid["calls"].count("/item/public_token/exchange") == 1


# Generated by the /gstack-ship coverage audit.
# Value: protects=an undecryptable stored connection (backup restored without the key) is
# an actionable 400 that never calls Plaid; fails_when=VaultDecryptionError is not caught
# (500) or the route stops mapping it; why_new=no test corrupts the stored token; seam=none;
# no_claim=a real key-file loss (ciphertext corrupted in the DB to stand in for it)
def test_undecryptable_connection_asks_to_reconnect(client, auth_headers, fake_plaid, db_session):
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    item = db_session.get(PlaidItem, item_id)
    blob = bytearray(item.access_token_enc)
    blob[-1] ^= 0xFF  # flip a tag byte: authentication fails
    item.access_token_enc = bytes(blob)
    db_session.commit()
    calls_before = len(fake_plaid["calls"])

    r = client.get(f"/api/plaid/items/{item_id}/accounts", headers=auth_headers)
    assert r.status_code == 400, r.text
    assert "Reconnect" in r.json()["detail"]
    assert len(fake_plaid["calls"]) == calls_before


# Generated by the /gstack-ship coverage audit.
# Value: protects=network failures and non-JSON error bodies become a PlaidError with only a
# code, with no chained exception that would log the request; fails_when=`from None` is
# dropped or a non-JSON body raises ValueError; why_new=only a JSON 400 was tested;
# seam=none; no_claim=real Plaid responses (httpx.post faked)
@pytest.mark.parametrize("respond, code", [
    (lambda: (_ for _ in ()).throw(httpx.ConnectError("connect failed")), "NETWORK_ERROR"),
    (lambda: httpx.Response(503, text="<html>Service Unavailable</html>"), "503"),
])
def test_plaid_transport_failures_carry_only_a_code(monkeypatch, plaid_keys, respond, code):
    monkeypatch.setattr(plaid_service.httpx, "post", lambda url, json, timeout: respond())
    with pytest.raises(plaid_service.PlaidError) as exc:
        plaid_service._post("/accounts/get", {"access_token": PLAID_ACCESS})
    assert exc.value.error_code == code
    assert exc.value.__cause__ is None
    assert exc.value.__context__ is None or exc.value.__suppress_context__
    assert PLAID_ACCESS not in str(exc.value)


# Generated by the /gstack-ship coverage audit.
# Value: protects=a Plaid institution named "American Express" is matched to the Amex
# templates and gets a suggestion; no institution gives none; fails_when=the issuer alias is
# removed (Amex accounts get no template suggestions); why_new=only Chase was tested;
# seam=none; no_claim=real Plaid institution names (one literal stands in)
def test_american_express_institution_uses_amex_templates():
    templates = plaid_service.issuer_templates("American Express")
    assert templates and {t.issuer for t in templates} == {"Amex"}
    match = plaid_service.suggest_template("Platinum Card", templates)
    assert match is not None and match.name == "American Express Platinum Card"
    assert plaid_service.issuer_templates(None) == []


# Generated by the /gstack-ship coverage audit (pass 2).
# Value: protects=an admin cannot read or import another user's bank connection; fails_when=
# the user_id check in _owned_item or the list_items filter is dropped; why_new=only profile
# ownership was tested; seam=none; no_claim=Plaid acceptance (row inserted directly, Plaid faked)
def test_someone_elses_connection_is_not_found(client, multi_user_headers, fake_plaid, db_session):
    from app.models.user import User

    client.post("/api/auth/register", json={"username": "guest", "password": "guestpass1"})
    r = client.post("/api/auth/login", json={"username": "guest", "password": "guestpass1"})
    guest_pid = _profile(client, {"Authorization": f"Bearer {r.json()['access_token']}"})
    guest = db_session.query(User).filter(User.username == "guest").one()
    item = PlaidItem(user_id=guest.id, profile_id=guest_pid, item_id="item-guest",
                     institution_name="Chase", access_token_enc=b"")
    db_session.add(item)
    db_session.flush()
    plaid_service.store_access_token(item, PLAID_ACCESS)
    db_session.commit()

    assert client.get("/api/plaid/items", headers=multi_user_headers).json() == []
    r = client.get(f"/api/plaid/items/{item.id}/accounts", headers=multi_user_headers)
    assert r.status_code == 404
    r = client.post(f"/api/plaid/items/{item.id}/import", headers=multi_user_headers, json={
        "accounts": [{"account_id": "acc-odd", "action": "create", "open_date": "2025-01-15"}]})
    assert r.status_code == 404
    assert fake_plaid["calls"] == []


# Generated by the /gstack-ship coverage audit (pass 2).
# Value: protects=a Plaid failure before a connection exists is a 502 naming only the code,
# and no plaid_items row is written; fails_when=the error mapping changes or the row is saved
# first; why_new=only /accounts/get errors were tested; seam=none; no_claim=Plaid acceptance
@pytest.mark.parametrize("failing_path, route, body", [
    ("/link/token/create", "/api/plaid/link-token", {}),
    ("/item/public_token/exchange", "/api/plaid/exchange", {"public_token": "pub-1"}),
])
def test_plaid_failure_before_connecting_writes_nothing(
    client, auth_headers, fake_plaid, monkeypatch, db_session, failing_path, route, body
):
    real_fake = plaid_service._post

    def _post(path, payload):
        if path == failing_path:
            raise plaid_service.PlaidError("INVALID_INPUT", "INVALID_REQUEST")
        return real_fake(path, payload)

    monkeypatch.setattr(plaid_service, "_post", _post)
    pid = _profile(client, auth_headers)
    r = client.post(route, headers=auth_headers, json={"profile_id": pid, **body})
    assert r.status_code == 502, r.text
    assert r.json()["detail"] == "Plaid error: INVALID_INPUT"
    assert db_session.query(PlaidItem).count() == 0


# Generated by the /gstack-ship coverage audit (pass 2).
# Value: protects=a soft-deleted card is never offered as the existing match for an account;
# fails_when=the deleted_at filter in accounts_with_suggestions is dropped; why_new=no deleted
# card in suggestion tests; seam=none; no_claim=Plaid acceptance (Plaid faked at _post)
def test_deleted_card_is_not_suggested(client, auth_headers, fake_plaid):
    pid = _profile(client, auth_headers)
    own = client.post("/api/cards", headers=auth_headers, json={
        "profile_id": pid, "card_name": "My Card", "issuer": "Chase", "last_digits": "2222",
    }).json()
    assert client.delete(f"/api/cards/{own['id']}", headers=auth_headers).status_code == 204
    rows = {a["account_id"]: a for a in _connect(client, auth_headers, pid)["accounts"]}
    suggestion = rows["acc-own"]["suggestion"]
    assert suggestion is None or suggestion["kind"] == "template", suggestion


# Generated by the /gstack-ship coverage audit (pass 2).
# Value: protects=only a 4-5 digit Plaid mask becomes last_digits, and the card is still
# created otherwise; fails_when=the isdigit/length guard is dropped (422 or junk digits);
# why_new=every fake mask was 4 digits; seam=none; no_claim=real Plaid masks (literals stand in)
@pytest.mark.parametrize("mask, expected", [("12", None), ("ab12", None), ("123456", None), ("12345", "12345")])
def test_last_digits_only_from_a_4_or_5_digit_mask(client, auth_headers, fake_plaid, monkeypatch, mask, expected):
    monkeypatch.setitem(ACCOUNTS[2], "mask", mask)
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    r = client.post(f"/api/plaid/items/{item_id}/import", headers=auth_headers, json={
        "accounts": [{"account_id": "acc-odd", "action": "create", "open_date": "2025-02-01"}]})
    assert r.status_code == 200, r.text
    card = client.get(f"/api/cards/{r.json()[0]['card_id']}", headers=auth_headers).json()
    assert card["last_digits"] == expected


# Generated by the /gstack-ship coverage audit (pass 2).
# Value: protects=a unique-link conflict found only at commit is a 409, not a 500, and the
# account stays on its old card; fails_when=the IntegrityError handler is removed; why_new=
def test_link_conflict_rolls_back_the_whole_import(client, auth_headers, fake_plaid, db_session):
    # A card outside validation's view (soft-deleted, link set directly) holds
    # acc-odd, standing in for a concurrent import; acc-csp in the same batch
    # must roll back with it.
    from app.models.card import Card

    pid = _profile(client, auth_headers)
    old = client.post("/api/cards", headers=auth_headers, json={
        "profile_id": pid, "card_name": "Old", "issuer": "Chase"}).json()["id"]
    assert client.delete(f"/api/cards/{old}", headers=auth_headers).status_code == 204
    db_session.get(Card, old).plaid_account_id = "acc-odd"
    db_session.commit()
    item_id = _connect(client, auth_headers, pid)["item"]["id"]

    r = client.post(f"/api/plaid/items/{item_id}/import", headers=auth_headers, json={"accounts": [
        {"account_id": "acc-csp", "action": "create", "open_date": "2025-02-01"},
        {"account_id": "acc-odd", "action": "create", "open_date": "2025-02-01"},
    ]})
    assert r.status_code == 409, r.text
    db_session.expire_all()
    assert db_session.query(Card).filter(Card.deleted_at.is_(None)).count() == 0
    assert db_session.query(Card).filter(Card.plaid_account_id == "acc-csp").count() == 0


def test_deleting_a_linked_card_frees_the_account(client, auth_headers, fake_plaid, db_session):
    from app.models.card import Card

    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    row = {"accounts": [{"account_id": "acc-odd", "action": "create", "open_date": "2025-02-01"}]}
    old = client.post(f"/api/plaid/items/{item_id}/import", headers=auth_headers, json=row).json()[0]["card_id"]
    assert client.delete(f"/api/cards/{old}", headers=auth_headers).status_code == 204

    r = client.post(f"/api/plaid/items/{item_id}/import", headers=auth_headers, json=row)
    assert r.status_code == 200, r.text
    db_session.expire_all()
    assert db_session.get(Card, old).plaid_account_id is None
    assert db_session.query(Card).filter(Card.deleted_at.is_(None)).count() == 1


def test_business_template_imports_as_business_card(client, auth_headers, fake_plaid):
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    r = client.post(f"/api/plaid/items/{item_id}/import", headers=auth_headers, json={"accounts": [
        {"account_id": "acc-odd", "action": "create", "template_id": "synchrony/sams_club_biz",
         "open_date": "2025-02-01"},
        {"account_id": "acc-own", "action": "create", "open_date": "2025-02-01"},
    ]})
    assert r.status_code == 200, r.text
    types = {c["id"]: c["card_type"] for c in client.get(
        "/api/cards", headers=auth_headers, params={"profile_id": pid}).json()}
    assert [types[row["card_id"]] for row in r.json()] == ["business", "personal"]


def _import_new(client, headers, item_id, account_id="acc-csp"):
    r = client.post(f"/api/plaid/items/{item_id}/import", headers=headers, json={"accounts": [
        {"account_id": account_id, "action": "create", "template_id": None, "open_date": "2024-01-01"}]})
    assert r.status_code == 200, r.text
    return r.json()[0]["card_id"]


def test_disconnect_removes_at_plaid_and_keeps_cards(client, auth_headers, fake_plaid, db_session):
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    card_id = _import_new(client, auth_headers, item_id)

    r = client.delete(f"/api/plaid/items/{item_id}", headers=auth_headers)
    assert r.status_code == 204
    assert fake_plaid["state"]["removed"] == 1
    db_session.expire_all()
    assert db_session.get(PlaidItem, item_id) is None
    card = client.get(f"/api/cards/{card_id}", headers=auth_headers)
    assert card.status_code == 200
    from app.models.card import Card
    row = db_session.get(Card, card_id)
    assert row.plaid_account_id is None and row.plaid_item_id is None

    # The same bank can be connected and the account linked again.
    item2 = _connect(client, auth_headers, pid, public_token="pub-2")
    acc = next(a for a in item2["accounts"] if a["account_id"] == "acc-csp")
    assert acc["linked_card_id"] is None


# Value: protects=a 1.6.0 link the migration left without a connection is cleared by disconnecting a bank in its profile, so the card can be linked again; fails_when=disconnect clears only cards with a matching plaid_item_id; why_new=pass-4 reviewers found the documented recovery returned 409; seam=fake Plaid; no_claim=a real multi-connection upgrade
def test_disconnect_clears_legacy_links_without_a_connection(client, auth_headers, fake_plaid, db_session):
    from app.models.card import Card
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    card_id = _import_new(client, auth_headers, item_id)
    db_session.get(Card, card_id).plaid_item_id = None  # as the migration leaves it
    db_session.commit()
    assert client.delete(f"/api/plaid/items/{item_id}", headers=auth_headers).status_code == 204
    db_session.expire_all()
    assert db_session.get(Card, card_id).plaid_account_id is None


def test_disconnect_plaid_failure_keeps_the_connection(client, auth_headers, fake_plaid, db_session):
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    fake_plaid["state"]["remove_error"] = "INTERNAL_SERVER_ERROR"
    r = client.delete(f"/api/plaid/items/{item_id}", headers=auth_headers)
    assert r.status_code == 502
    assert PLAID_ACCESS not in r.text
    db_session.expire_all()
    assert db_session.get(PlaidItem, item_id) is not None


def test_disconnect_treats_an_already_removed_item_as_done(client, auth_headers, fake_plaid, db_session):
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    fake_plaid["state"]["remove_error"] = "ITEM_NOT_FOUND"
    assert client.delete(f"/api/plaid/items/{item_id}", headers=auth_headers).status_code == 204


def test_disconnect_drops_an_undecryptable_connection(client, auth_headers, fake_plaid, db_session):
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    item = db_session.get(PlaidItem, item_id)
    item.access_token_enc = b"not-a-valid-ciphertext-" + secrets.token_bytes(16)
    db_session.commit()
    assert client.delete(f"/api/plaid/items/{item_id}", headers=auth_headers).status_code == 204
    assert fake_plaid["state"]["removed"] == 0


def test_profile_delete_removes_items_first(client, auth_headers, fake_plaid, db_session):
    pid = _profile(client, auth_headers)
    _connect(client, auth_headers, pid)
    _connect(client, auth_headers, pid, public_token="pub-2")
    assert client.delete(f"/api/profiles/{pid}", headers=auth_headers).status_code == 204
    assert fake_plaid["state"]["removed"] == 2
    db_session.expire_all()
    assert db_session.query(PlaidItem).count() == 0


def test_profile_delete_keeps_the_profile_when_plaid_fails(client, auth_headers, fake_plaid, db_session):
    pid = _profile(client, auth_headers)
    _connect(client, auth_headers, pid)
    fake_plaid["state"]["remove_error"] = "INTERNAL_SERVER_ERROR"
    r = client.delete(f"/api/profiles/{pid}", headers=auth_headers)
    assert r.status_code == 502
    assert "not deleted" in r.json()["detail"]
    db_session.expire_all()
    assert db_session.query(PlaidItem).count() == 1
    assert client.get(f"/api/profiles/{pid}/524", headers=auth_headers).status_code == 200


def test_exchange_failure_after_token_removes_the_new_item(client, auth_headers, fake_plaid, monkeypatch, db_session):
    pid = _profile(client, auth_headers)

    def broken(item, value):
        raise RuntimeError("encryption key missing")

    monkeypatch.setattr(plaid_service, "store_access_token", broken)
    with pytest.raises(RuntimeError):
        client.post("/api/plaid/exchange", headers=auth_headers, json={
            "profile_id": pid, "public_token": "pub-1", "institution_name": "Chase"})
    assert fake_plaid["state"]["removed"] == 1
    db_session.expire_all()
    assert db_session.query(PlaidItem).count() == 0


def test_concurrent_exchange_conflict_is_409_and_keeps_the_item(client, auth_headers, fake_plaid, monkeypatch):
    from sqlalchemy.exc import IntegrityError
    pid = _profile(client, auth_headers)

    def collide(item, value):
        raise IntegrityError("INSERT", {}, Exception("unique item_id"))

    monkeypatch.setattr(plaid_service, "store_access_token", collide)
    r = client.post("/api/plaid/exchange", headers=auth_headers, json={
        "profile_id": pid, "public_token": "pub-1", "institution_name": "Chase"})
    assert r.status_code == 409
    # Same item_id means the other row's Item: removing it would cut that connection.
    assert fake_plaid["state"]["removed"] == 0


def test_plaid_calls_fail_cleanly_once_keys_are_removed(monkeypatch):
    monkeypatch.setattr(settings, "plaid_client_id", None)
    with pytest.raises(plaid_service.PlaidError) as exc:
        plaid_service._post("/item/remove", {"access_token": PLAID_ACCESS})
    assert exc.value.error_code == "PLAID_NOT_CONFIGURED"


def test_reconnect_uses_update_mode_and_clears_login_required(
        client, auth_headers, fake_plaid, monkeypatch, db_session):
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    item = db_session.get(PlaidItem, item_id)
    item.status = "login_required"
    db_session.commit()
    seen = {}
    real = plaid_service._post

    def _post(path, body):
        if path == "/link/token/create":
            seen.update(body)
            return {"link_token": "link-update-1"}
        return real(path, body)

    monkeypatch.setattr(plaid_service, "_post", _post)
    r = client.post("/api/plaid/link-token", headers=auth_headers, json={"profile_id": pid, "item_id": item_id})
    assert r.status_code == 200 and r.json()["link_token"] == "link-update-1"
    assert seen["access_token"] == PLAID_ACCESS and "products" not in seen
    assert PLAID_ACCESS not in r.text

    r = client.post(f"/api/plaid/items/{item_id}/reconnected", headers=auth_headers)
    assert r.status_code == 200 and r.json()["status"] == "ok"


# Value: protects=a card opened after connecting can be shared without disconnecting; fails_when=the update-mode token omits account selection, or a plain Reconnect starts asking for accounts; why_new=a new BofA card never showed up under Link accounts; seam=plaid_service._post; no_claim=what Plaid Link shows the user
def test_find_new_cards_turns_on_account_selection(client, auth_headers, fake_plaid, monkeypatch):
    pid = _profile(client, auth_headers)
    item_id = _connect(client, auth_headers, pid)["item"]["id"]
    bodies = []
    real = plaid_service._post

    def _post(path, body):
        if path == "/link/token/create":
            bodies.append(body)
            return {"link_token": "link-update-2"}
        return real(path, body)

    monkeypatch.setattr(plaid_service, "_post", _post)
    r = client.post("/api/plaid/link-token", headers=auth_headers,
                    json={"profile_id": pid, "item_id": item_id, "add_accounts": True})
    assert r.status_code == 200
    assert bodies[-1]["access_token"] == PLAID_ACCESS
    assert bodies[-1]["update"] == {"account_selection_enabled": True}
    assert "products" not in bodies[-1]

    r = client.post("/api/plaid/link-token", headers=auth_headers, json={"profile_id": pid, "item_id": item_id})
    assert r.status_code == 200 and "update" not in bodies[-1]

    r = client.post("/api/plaid/link-token", headers=auth_headers, json={"profile_id": pid, "add_accounts": True})
    assert r.status_code == 400


# Value: protects=an unknown bank gets no template suggestion; fails_when=issuer names match inside other words ("platypus bank" has "us bank", "citizens" has "citi"); why_new=found in the Plaid sandbox walk-through; seam=none; no_claim=fuzzy name scoring
def test_issuer_match_uses_whole_words():
    issuers = lambda name: {t.issuer for t in plaid_service.issuer_templates(name)}
    assert issuers("First Platypus Bank") == set()
    assert issuers("Citizens Bank") == {"Citizens"}
    assert issuers("U.S. Bank") == {"US Bank"}
    assert issuers("Chase") == {"Chase"}
