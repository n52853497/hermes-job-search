from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from hermes_job_search import drafts as drafts_mod
from hermes_job_search import mail as mail_mod
from hermes_job_search.mail import (
    MailError,
    build_email_draft,
    recipient_from_job,
    smtp_status,
)
from hermes_job_search.profile import parse_profile
from hermes_job_search.store import Store
from tests.conftest import SAMPLE_PROFILE

fastapi = pytest.importorskip("fastapi")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


class FakeSMTP:
    sent: list = []
    logins: list = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def starttls(self):
        pass

    def login(self, username, password):
        FakeSMTP.logins.append((username, password))

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def send_message(self, message):
        FakeSMTP.sent.append(message)


@pytest.fixture
def fake_smtp(monkeypatch):
    FakeSMTP.sent = []
    FakeSMTP.logins = []
    monkeypatch.setattr(mail_mod.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(mail_mod.smtplib, "SMTP_SSL", FakeSMTP)
    return FakeSMTP


def write_smtp(home: Path, **overrides):
    cfg = {"host": "smtp.test.invalid", "port": 587, "username": "u", "password": "geheim",
           "from": "lars@example.invalid", "starttls": True}
    cfg.update(overrides)
    path = home / "smtp.json"
    path.write_text(json.dumps(cfg), encoding="utf-8")
    path.chmod(0o600)
    return path


def seed_job(home: Path, description: str = "Java SQL. Bitte Anschreiben an jobs@acme.invalid senden."):
    store = Store(home / "state.db")
    job_id = store.upsert_job({
        "source": "greenhouse", "source_id": "d1", "url": "https://x/d1",
        "title": "Senior Data Engineer", "company": "Acme", "location": "Hamburg",
        "description": description,
    })["id"]
    store.save_score(job_id, 4.5, "apply", ["Python"], [], "rules")
    return store, job_id


def test_recipient_comes_from_posting_and_skips_noreply():
    assert recipient_from_job({"description": "Kontakt: Jobs@Acme.invalid."}) == "jobs@acme.invalid"
    assert recipient_from_job({"description": "no-reply@acme.invalid, anna@acme.invalid"}) == "anna@acme.invalid"
    assert recipient_from_job({"description": "keine Adresse"}) == ""


def test_build_email_draft_uses_profile_facts_and_cover_letter_flag():
    profile = parse_profile(SAMPLE_PROFILE)
    job = {"title": "Senior Data Engineer", "company": "Acme",
           "description": "Anschreiben an jobs@acme.invalid"}
    de = build_email_draft(job, profile, language="de", cover_letter=True)
    assert de["to_addr"] == "jobs@acme.invalid"
    assert de["subject"] == "Bewerbung als Senior Data Engineer – Lars Beispiel"
    assert "Sehr geehrte Damen und Herren," in de["body"]
    assert "bei Acme" in de["body"] and "Anschreiben" in de["body"]
    assert "Lebenslauf" in de["body"]

    no_letter = build_email_draft(job, profile, language="de", cover_letter=False)
    assert "Anschreiben" not in no_letter["body"]

    en = build_email_draft(job, profile, language="en", cover_letter=False)
    assert en["subject"].startswith("Application: Senior Data Engineer")
    assert "Dear Sir or Madam," in en["body"]


def test_draft_lifecycle_and_tracker_update(profile_home, fake_smtp):
    store, job_id = seed_job(profile_home)
    draft = drafts_mod.create_draft(profile_home, store, job_id)
    assert draft["status"] == "draft" and draft["cover_letter"] == 1
    assert draft["to_addr"] == "jobs@acme.invalid"
    folder = Path(draft["docs_dir"])
    assert (folder / "resume.pdf").exists() and (folder / "cover_letter.pdf").exists()

    # editing after approval resets to draft
    store.set_draft_status(draft["id"], "approved")
    edited = store.update_draft(draft["id"], subject="Neuer Betreff")
    assert edited["status"] == "draft" and edited["approved_at"] is None

    # sending requires approval and a private smtp.json
    with pytest.raises(drafts_mod.DraftError, match="freigegeben"):
        drafts_mod.send_draft(profile_home, store, draft["id"], cfg={"host": "x", "from": "a@b.de"})

    smtp_file = write_smtp(profile_home)
    smtp_file.chmod(0o644)
    assert smtp_status(profile_home)["configured"] is False
    smtp_file.chmod(0o600)
    assert smtp_status(profile_home)["configured"] is True

    store.set_draft_status(draft["id"], "approved")
    sent = drafts_mod.send_draft(profile_home, store, draft["id"])
    assert sent["status"] == "sent" and sent["sent_at"]
    assert len(fake_smtp.sent) == 1
    message = fake_smtp.sent[0]
    assert message["To"] == "jobs@acme.invalid"
    attachments = [part.get_filename() for part in message.iter_attachments()]
    assert attachments == ["Lebenslauf.pdf", "Anschreiben.pdf"]
    # tracker switched to applied
    apps = store.list_applications()
    assert apps and apps[0]["status"] == "applied" and apps[0]["job_id"] == job_id
    # sent drafts are frozen
    with pytest.raises(ValueError, match="bereits gesendet"):
        store.update_draft(draft["id"], subject="x")
    store.close()


def test_approve_auto_sends_when_setting_enabled(profile_home, fake_smtp):
    store, job_id = seed_job(profile_home)
    write_smtp(profile_home)
    draft = drafts_mod.create_draft(profile_home, store, job_id)
    result = drafts_mod.approve_draft(profile_home, store, draft["id"], auto_send=True)
    assert result["status"] == "sent" and len(fake_smtp.sent) == 1
    store.close()


def test_approve_without_smtp_keeps_approval_and_reports_why(profile_home, fake_smtp):
    store, job_id = seed_job(profile_home)
    draft = drafts_mod.create_draft(profile_home, store, job_id)
    result = drafts_mod.approve_draft(profile_home, store, draft["id"], auto_send=True)
    assert result["status"] == "approved"
    assert "SMTP nicht eingerichtet" in result["send_error"]
    assert fake_smtp.sent == []
    with pytest.raises(MailError, match="SMTP nicht eingerichtet"):
        drafts_mod.send_draft(profile_home, store, draft["id"])
    store.close()


def load_plugin_api():
    path = Path(__file__).resolve().parents[1] / "dashboard" / "plugin_api.py"
    spec = importlib.util.spec_from_file_location("hermes_job_search_dashboard_api_drafts", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_drafts_api_create_edit_approve_and_settings(profile_home, fake_smtp):
    module = load_plugin_api()
    app = FastAPI()
    app.include_router(module.router, prefix="/api/plugins/hermes-job-search")
    client = TestClient(app)
    base = "/api/plugins/hermes-job-search"

    store, job_id = seed_job(profile_home)
    store.close()
    listing = client.get(f"{base}/drafts").json()
    assert listing["drafts"] == [] and listing["smtp"]["configured"] is False
    assert [c["id"] for c in listing["candidates"]] == [job_id]

    created = client.post(f"{base}/drafts", json={"job_id": job_id})
    assert created.status_code == 200
    draft = created.json()
    assert draft["status"] == "draft" and draft["files"]["resume_pdf"] is True
    assert draft["files"]["cover_letter_pdf"] is True

    patched = client.patch(f"{base}/drafts/{draft['id']}",
                           json={"to_addr": "neu@acme.invalid", "subject": "Hi"})
    assert patched.status_code == 200 and patched.json()["to_addr"] == "neu@acme.invalid"

    approved = client.post(f"{base}/drafts/{draft['id']}/approve", json={}).json()
    assert approved["status"] == "approved"

    # sending without smtp.json is a 400 with a clear reason
    failed = client.post(f"{base}/drafts/{draft['id']}/send")
    assert failed.status_code == 400 and "SMTP" in failed.json()["detail"]

    write_smtp(profile_home)
    sent = client.post(f"{base}/drafts/{draft['id']}/send")
    assert sent.status_code == 200 and sent.json()["status"] == "sent"
    assert len(fake_smtp.sent) == 1

    settings = client.post(f"{base}/drafts/settings", json={"auto_send_after_approve": True})
    assert settings.status_code == 200
    assert client.get(f"{base}/drafts").json()["auto_send_after_approve"] is True

    file_res = client.get(f"{base}/drafts/{draft['id']}/file/resume.pdf")
    assert file_res.status_code == 200 and file_res.content.startswith(b"%PDF")
