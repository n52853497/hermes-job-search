from __future__ import annotations

import base64
import json
import smtplib
import stat
import time
import urllib.parse
from pathlib import Path

import pytest

from hermes_job_search import drafts as drafts_mod
from hermes_job_search import mail as mail_mod
from hermes_job_search import microsoft_oauth as ms
from hermes_job_search.mail import _smtp_auth_error_message
from tests.test_dashboard_api import load_plugin_api, make_client
from tests.test_drafts import seed_job, write_smtp

CLIENT_ID = "11111111-2222-4333-8444-555555555555"
OTHER_CLIENT_ID = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"


def id_token_for(email: str) -> str:
    payload = base64.urlsafe_b64encode(
        json.dumps({"preferred_username": email}).encode("utf-8")
    ).rstrip(b"=").decode("ascii")
    return "eyJhbGciOiJub25lIn0." + payload + ".sig"


class FakeAuth:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict[str, str], dict[str, str]]] = []
        self.poll_ready = False

    def __call__(self, url: str, *, data: bytes, headers: dict[str, str], timeout: int = 30):
        form = dict(urllib.parse.parse_qsl(data.decode("utf-8")))
        self.calls.append((url, form, headers))
        if url.endswith("/devicecode"):
            assert headers["Content-Type"] == "application/x-www-form-urlencoded"
            return 200, {
                "device_code": "DEVICE-SECRET", "user_code": "ABCD-EFGH",
                "verification_uri": "https://microsoft.com/devicelogin",
                "expires_in": 900, "interval": 5, "message": "enter code",
            }
        if url.endswith("/token"):
            if form.get("grant_type") == "urn:ietf:params:oauth:grant-type:device_code":
                if not self.poll_ready:
                    return 400, {"error": "authorization_pending"}
                return 200, {
                    "access_token": "ACCESS-SECRET", "refresh_token": "REFRESH-SECRET",
                    "expires_in": 3600, "id_token": id_token_for("lars@outlook.invalid"),
                    "scope": ms._SCOPE, "token_type": "Bearer",
                }
            if form.get("grant_type") == "refresh_token":
                assert form["refresh_token"] == "REFRESH-SECRET"
                return 200, {
                    "access_token": "ACCESS-FRESH", "refresh_token": "REFRESH-FRESH",
                    "expires_in": 3600,
                }
        raise AssertionError(f"unexpected URL {url}")


def test_config_private_guid_validation_and_disconnect(home: Path):
    with pytest.raises(ms.OAuthError, match="GUID"):
        ms.save_oauth_config(home, client_id="not-a-guid")
    with pytest.raises(ms.OAuthError, match="Tenant"):
        ms.save_oauth_config(home, client_id=CLIENT_ID, tenant="../evil")

    status = ms.save_oauth_config(home, client_id=CLIENT_ID, tenant="consumers")
    path = home / "oauth.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert status["configured"] is True and status["connected"] is False
    assert status["client_id"] == CLIENT_ID and status["tenant"] == "consumers"
    assert "access_token" not in json.dumps(status)

    raw = json.loads(path.read_text(encoding="utf-8"))
    raw.update({"access_token": "A-SECRET", "refresh_token": "R-SECRET", "expires_at": time.time() + 3600})
    path.write_text(json.dumps(raw), encoding="utf-8")
    path.chmod(0o600)
    assert ms.oauth_status(home)["connected"] is True
    assert "SECRET" not in json.dumps(ms.oauth_status(home))

    # Same app keeps tokens; another client id drops them.
    ms.save_oauth_config(home, client_id=CLIENT_ID, tenant="consumers")
    assert ms.oauth_status(home)["connected"] is True
    ms.save_oauth_config(home, client_id=OTHER_CLIENT_ID, tenant="consumers")
    assert ms.oauth_status(home)["connected"] is False
    assert "A-SECRET" not in path.read_text(encoding="utf-8")

    path.chmod(0o644)
    assert ms.oauth_status(home)["configured"] is False
    path.chmod(0o600)
    disconnected = ms.disconnect_microsoft(home)
    assert disconnected["configured"] is True and disconnected["connected"] is False


def test_device_flow_polls_to_connected_without_leaking_tokens(home: Path):
    fake = FakeAuth()
    started = ms.start_device_login(home, client_id=CLIENT_ID, tenant="consumers", request=fake)
    assert started["user_code"] == "ABCD-EFGH"
    assert started["verification_uri"] == "https://microsoft.com/devicelogin"
    assert "device_code" not in started and "DEVICE-SECRET" not in json.dumps(started)
    url, form, _ = fake.calls[0]
    assert url == "https://login.microsoftonline.com/consumers/oauth2/v2.0/devicecode"
    assert form["client_id"] == CLIENT_ID
    assert "https://outlook.office.com/SMTP.Send" in form["scope"]
    assert "offline_access" in form["scope"]

    pending = ms.poll_device_login(home, request=fake)
    assert pending["pending"] is True and pending["status"] == "authorization_pending"
    assert "ACCESS-SECRET" not in json.dumps(pending)
    assert "REFRESH-SECRET" not in json.dumps(pending)

    fake.poll_ready = True
    result = ms.poll_device_login(home, request=fake)
    assert result["connected"] is True and result["account"] == "lars@outlook.invalid"
    assert "SECRET" not in json.dumps(result)
    stored = json.loads((home / "oauth.json").read_text(encoding="utf-8"))
    assert stored["access_token"] == "ACCESS-SECRET"
    assert stored["refresh_token"] == "REFRESH-SECRET"
    assert stat.S_IMODE((home / "oauth.json").stat().st_mode) == 0o600
    backups = list((home / "backups").glob("oauth-*.json"))
    assert backups and all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in backups)
    assert ms.oauth_status(home)["connected"] is True

    # Polling without a pending login is a safe error.
    with pytest.raises(ms.OAuthError, match="Keine laufende"):
        ms.poll_device_login(home, request=fake)


def test_token_refresh_keeps_tokens_private_and_clears_on_invalid_grant(home: Path):
    raw = {
        "client_id": CLIENT_ID, "tenant": "consumers", "access_token": "OLD-ACCESS",
        "refresh_token": "REFRESH-SECRET", "expires_at": int(time.time()) - 60,
        "account": "lars@outlook.invalid",
    }
    path = home / "oauth.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    path.chmod(0o600)

    fake = FakeAuth()
    token = ms.ensure_access_token(home, request=fake)
    assert token == "ACCESS-FRESH"
    url, form, _ = fake.calls[0]
    assert url == "https://login.microsoftonline.com/consumers/oauth2/v2.0/token"
    assert form["grant_type"] == "refresh_token" and form["refresh_token"] == "REFRESH-SECRET"
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["refresh_token"] == "REFRESH-FRESH" and stored["access_token"] == "ACCESS-FRESH"

    def invalid_grant(*_a, **_k):
        return 400, {"error": "invalid_grant", "error_description": "refresh token expired"}

    raw["expires_at"] = int(time.time()) - 60
    path.write_text(json.dumps(raw), encoding="utf-8")
    path.chmod(0o600)
    with pytest.raises(ms.OAuthError, match="abgelaufen") as exc_info:
        ms.ensure_access_token(home, request=invalid_grant)
    assert "REFRESH-SECRET" not in str(exc_info.value)
    assert ms.oauth_status(home)["connected"] is False


class FakeOAuthSMTP:
    sent: list = []
    auths: list = []
    logins: list = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def starttls(self):
        pass

    def auth(self, mechanism, authobject):
        value = authobject()
        FakeOAuthSMTP.auths.append((mechanism, value))

    def login(self, username, password):
        FakeOAuthSMTP.logins.append((username, password))

    def noop(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def send_message(self, message):
        FakeOAuthSMTP.sent.append(message)


@pytest.fixture
def fake_oauth_smtp(monkeypatch):
    FakeOAuthSMTP.sent = []
    FakeOAuthSMTP.auths = []
    FakeOAuthSMTP.logins = []
    monkeypatch.setattr(mail_mod.smtplib, "SMTP", FakeOAuthSMTP)
    monkeypatch.setattr(mail_mod.smtplib, "SMTP_SSL", FakeOAuthSMTP)
    return FakeOAuthSMTP


def write_connected_oauth(home: Path) -> None:
    data = {
        "client_id": CLIENT_ID, "tenant": "consumers", "access_token": "ACCESS-SECRET",
        "refresh_token": "REFRESH-SECRET", "expires_at": int(time.time()) + 3600,
        "account": "lars@outlook.invalid",
    }
    path = home / "oauth.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(0o600)


def test_draft_send_uses_xoauth2_when_connected_and_ignores_smtp_password(profile_home, fake_oauth_smtp):
    home = profile_home
    store, job_id = seed_job(home)
    write_smtp(home, username="smtp-user-not-used")
    write_connected_oauth(home)
    draft = drafts_mod.create_draft(home, store, job_id)
    store.set_draft_status(draft["id"], "approved")
    sent = drafts_mod.send_draft(home, store, draft["id"])
    assert sent["status"] == "sent"
    assert fake_oauth_smtp.logins == []
    assert len(fake_oauth_smtp.auths) == 1
    mechanism, value = fake_oauth_smtp.auths[0]
    assert mechanism == "XOAUTH2"
    assert value == "user=lars@outlook.invalid\x01auth=Bearer ACCESS-SECRET\x01\x01"
    assert len(fake_oauth_smtp.sent) == 1
    assert fake_oauth_smtp.sent[0]["To"] == "jobs@acme.invalid"
    names = [part.get_filename() for part in fake_oauth_smtp.sent[0].iter_attachments()]
    assert "Lebenslauf.pdf" in names
    store.close()


def test_smtp_connection_test_uses_xoauth2_when_token_given(profile_home, fake_oauth_smtp):
    write_smtp(profile_home, starttls=True, ssl=False)
    result = mail_mod.test_smtp_connection(
        profile_home, access_token="ACCESS-SECRET", username="lars@outlook.invalid")
    assert result["ok"] is True and "Microsoft-OAuth" in result["detail"]
    assert fake_oauth_smtp.auths == [("XOAUTH2", "user=lars@outlook.invalid\x01auth=Bearer ACCESS-SECRET\x01\x01")]
    assert fake_oauth_smtp.logins == []


def test_smtp_auth_error_recognizes_server_side_mailbox_block():
    exc = smtplib.SMTPAuthenticationError(
        535, b"5.7.139 Authentication unsuccessful, SmtpClientAuthentication is disabled for the Mailbox.")
    msg = _smtp_auth_error_message(exc)
    assert "SmtpClientAuthentication is disabled" in msg and "anderen SMTP-Anbieter" in msg


def test_oauth_api_endpoints_and_drafts_payload(profile_home, monkeypatch):
    module = load_plugin_api()
    client = make_client(module)
    base = "/api/plugins/hermes-job-search"

    status = client.get(f"{base}/oauth/microsoft/status").json()
    assert status["configured"] is False and status["connected"] is False
    assert client.post(f"{base}/oauth/microsoft/config", json={"client_id": "bad"}).status_code == 400

    saved = client.post(f"{base}/oauth/microsoft/config", json={"client_id": CLIENT_ID, "tenant": "consumers"})
    assert saved.status_code == 200 and saved.json()["configured"] is True
    assert "ACCESS-SECRET" not in saved.text

    monkeypatch.setattr(module, "start_device_login", lambda home, *, client_id, tenant: {
        "pending": True, "user_code": "ABCD-EFGH",
        "verification_uri": "https://microsoft.com/devicelogin", "interval": 5,
    })
    device = client.post(f"{base}/oauth/microsoft/device", json={"client_id": CLIENT_ID, "tenant": "consumers"})
    assert device.status_code == 200
    assert device.json()["user_code"] == "ABCD-EFGH" and "device_code" not in device.json()

    monkeypatch.setattr(module, "poll_device_login", lambda home: {"pending": True, "status": "authorization_pending"})
    poll = client.post(f"{base}/oauth/microsoft/poll", json={})
    assert poll.status_code == 200 and poll.json()["pending"] is True

    monkeypatch.setattr(module, "poll_device_login", lambda home: {
        "configured": True, "connected": True, "account": "lars@outlook.invalid",
        "client_id": CLIENT_ID, "tenant": "consumers",
    })
    connected = client.post(f"{base}/oauth/microsoft/poll", json={})
    assert connected.status_code == 200 and connected.json()["connected"] is True

    write_connected_oauth(profile_home)
    drafts = client.get(f"{base}/drafts").json()
    assert drafts["oauth"]["connected"] is True
    assert "SECRET" not in json.dumps(drafts)

    # The SMTP test endpoint uses the OAuth token when connected.
    seen = {}

    def fake_test(home, *, access_token=None, username=None):
        seen["token"] = access_token
        seen["username"] = username
        return {"ok": True, "detail": "SMTP-Verbindung und Microsoft-OAuth-Anmeldung erfolgreich."}

    monkeypatch.setattr(module, "test_smtp_connection", fake_test)
    monkeypatch.setattr(module, "ensure_access_token", lambda home: "ACCESS-SECRET")
    tested = client.post(f"{base}/smtp/test", json={})
    assert tested.status_code == 200 and "Microsoft-OAuth" in tested.json()["detail"]
    assert seen["token"] == "ACCESS-SECRET" and seen["username"] == "lars@outlook.invalid"
    assert "ACCESS-SECRET" not in tested.text

    monkeypatch.setattr(module, "disconnect_microsoft", lambda home: {
        "configured": True, "connected": False, "account": "", "client_id": CLIENT_ID,
        "tenant": "consumers", "detail": "Client-ID gespeichert – noch nicht mit Microsoft angemeldet.",
    })
    out = client.post(f"{base}/oauth/microsoft/disconnect", json={})
    assert out.status_code == 200 and out.json()["connected"] is False
