from __future__ import annotations

import json
import smtplib
import stat

import pytest

from hermes_job_search.mail import (
    MailError,
    _smtp_auth_error_message,
    save_smtp_config,
    smtp_config,
    smtp_settings,
)
from hermes_job_search.mail import test_smtp_connection as probe_smtp
from tests.test_dashboard_api import load_plugin_api, make_client


def test_smtp_settings_are_private_and_never_echo_password(profile_home):
    home = profile_home
    saved = save_smtp_config(
        home, host="smtp.example.de", port=587, username="jobs@example.de",
        password="S3CRET-PASS", from_addr="jobs@example.de", starttls=True, ssl=False,
    )
    path = home / "smtp.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert "S3CRET-PASS" not in json.dumps(saved)
    assert saved["configured"] is True and saved["password_set"] is True
    assert saved["host"] == "smtp.example.de" and saved["port"] == 587
    assert saved["from_addr"] == "jobs@example.de"
    assert smtp_config(home)["password"] == "S3CRET-PASS"

    # Blank password on a later save keeps the stored one; backup is private too.
    save_smtp_config(
        home, host="smtp.example.de", port=465, username="jobs@example.de",
        password="", from_addr="jobs@example.de", starttls=False, ssl=True,
    )
    raw = json.loads(path.read_text(encoding="utf-8"))
    assert raw["password"] == "S3CRET-PASS" and raw["port"] == 465 and raw["ssl"] is True
    backups = sorted((home / "backups").glob("smtp-*.json"))
    assert backups and stat.S_IMODE(backups[0].stat().st_mode) == 0o600
    assert "S3CRET-PASS" not in json.dumps(smtp_settings(home))

    with pytest.raises(ValueError, match="SMTP-Host"):
        save_smtp_config(home, host="https://smtp.example.de", from_addr="jobs@example.de")
    with pytest.raises(ValueError, match="Absenderadresse"):
        save_smtp_config(home, host="smtp.example.de", from_addr="keine-mail")
    with pytest.raises(ValueError, match="Port"):
        save_smtp_config(home, host="smtp.example.de", port=70000, from_addr="jobs@example.de")


def test_smtp_settings_api_and_test_endpoint(profile_home, monkeypatch):
    module = load_plugin_api()
    client = make_client(module)
    base = "/api/plugins/hermes-job-search"

    before = client.get(f"{base}/smtp").json()
    assert before["configured"] is False and before["password_set"] is False

    saved = client.post(f"{base}/smtp", json={
        "host": "smtp.example.de", "port": 587, "username": "jobs@example.de",
        "password": "S3CRET-PASS", "from_addr": "jobs@example.de",
        "starttls": True, "ssl": False,
    })
    assert saved.status_code == 200 and saved.json()["configured"] is True
    assert "S3CRET-PASS" not in saved.text
    got = client.get(f"{base}/smtp")
    assert got.json()["password_set"] is True and "S3CRET-PASS" not in got.text

    drafts = client.get(f"{base}/drafts").json()
    assert drafts["smtp"]["configured"] is True and "S3CRET-PASS" not in json.dumps(drafts)

    # A failing connection test is reported as a safe 400 message.
    monkeypatch.setattr(module, "test_smtp_connection",
                        lambda *_a, **_k: (_ for _ in ()).throw(MailError("SMTP-Anmeldung fehlgeschlagen")))
    bad = client.post(f"{base}/smtp/test", json={})
    assert bad.status_code == 400 and "Anmeldung" in bad.json()["detail"]

    monkeypatch.setattr(module, "test_smtp_connection",
                        lambda *_a, **_k: {"ok": True, "detail": "SMTP-Verbindung und Anmeldung erfolgreich."})
    ok = client.post(f"{base}/smtp/test", json={})
    assert ok.status_code == 200 and ok.json()["ok"] is True

    bad_req = client.post(f"{base}/smtp", json={"host": "smtp.example.de", "from_addr": "x"})
    assert bad_req.status_code == 400


def test_smtp_connection_requires_private_config(profile_home):
    with pytest.raises(MailError, match="nicht eingerichtet"):
        probe_smtp(profile_home)
    save_smtp_config(profile_home, host="smtp.example.de", from_addr="jobs@example.de")
    (profile_home / "smtp.json").chmod(0o644)
    with pytest.raises(MailError, match="nicht eingerichtet"):
        probe_smtp(profile_home)


def test_basic_auth_disabled_error_explains_oauth_requirement():
    exc = smtplib.SMTPAuthenticationError(
        535, b"5.7.139 Authentication unsuccessful, basic authentication is disabled.")
    msg = _smtp_auth_error_message(exc)
    assert "5.7.139" in msg and "OAuth2" in msg and "App-Passwort" in msg
    generic = _smtp_auth_error_message(smtplib.SMTPAuthenticationError(535, b"authentication failed"))
    assert "Benutzername/Passwort" in generic
