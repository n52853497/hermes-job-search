from __future__ import annotations

import importlib.util
import sys

import pytest

from hermes_job_search.store import Store

fastapi = pytest.importorskip("fastapi")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


def make_client(module):
    app = FastAPI()
    app.include_router(module.router, prefix="/api/plugins/hermes-job-search")
    return TestClient(app)


def load_plugin_api():
    from pathlib import Path

    path = Path(__file__).resolve().parents[1] / "dashboard" / "plugin_api.py"
    spec = importlib.util.spec_from_file_location("hermes_job_search_dashboard_api", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def test_overview_empty(profile_home):
    module = load_plugin_api()
    client = make_client(module)
    res = client.get("/api/plugins/hermes-job-search/overview")
    assert res.status_code == 200
    body = res.json()
    assert body["stats"]["jobs"] == 0
    assert body["profile"]["present"] is True
    assert body["statuses"] == ["saved", "draft", "applied", "interview", "offer", "rejected", "withdrawn"]


def test_job_detail_track_and_jobs_list(profile_home):
    module = load_plugin_api()
    store = Store(profile_home / "state.db")
    jid = store.upsert_job({
        "source": "greenhouse", "source_id": "1", "url": "https://x/1", "title": "Data Engineer",
        "company": "Acme", "description": "Python",
    })["id"]
    store.save_score(jid, 4.5, "apply", ["passt"], [], "rules")
    store.close()

    client = make_client(module)
    base = "/api/plugins/hermes-job-search"

    jobs = client.get(f"{base}/jobs?min_score=4").json()
    assert jobs["count"] == 1 and jobs["jobs"][0]["id"] == jid

    detail = client.get(f"{base}/job/{jid}")
    assert detail.status_code == 200 and detail.json()["company"] == "Acme"
    assert client.get(f"{base}/job/missing").status_code == 404

    tracked = client.post(f"{base}/track", json={"job_id": jid, "status": "applied"})
    assert tracked.status_code == 200
    app = tracked.json()["application"]
    assert app["status"] == "applied" and app["next_followup_at"]

    updated = client.post(f"{base}/track", json={"application_id": app["id"], "status": "rejected"})
    assert updated.json()["application"]["next_followup_at"] is None

    bad = client.post(f"{base}/track", json={"job_id": jid, "status": "nonsense"})
    assert bad.status_code == 400


def test_scan_endpoint_uses_run_scan(profile_home, monkeypatch):
    module = load_plugin_api()
    seen = {}

    def fake_run_scan(home, only=None):
        seen["only"] = only
        return {"new": 1, "scored": 1, "errors": [], "sources": {}}

    monkeypatch.setattr(module, "run_scan", fake_run_scan)
    client = make_client(module)
    res = client.post("/api/plugins/hermes-job-search/scan?source=ashby")
    assert res.status_code == 200 and res.json()["new"] == 1
    assert seen["only"] == "ashby"


def test_scan_endpoint_refuses_without_profile(home):
    module = load_plugin_api()
    client = make_client(module)
    res = client.post("/api/plugins/hermes-job-search/scan")
    assert res.status_code == 400


CV_TEXT = """Lars Beispiel
lars@example.invalid
Hamburg

Berufserfahrung
Senior Data Engineer — Beispiel GmbH   2021 – 2024
- Pipelines mit dbt und Airflow gebaut

Kenntnisse
Programmiersprachen: Python, SQL
"""


def test_profile_get_put_and_cv_import(profile_home):
    module = load_plugin_api()
    client = make_client(module)
    base = "/api/plugins/hermes-job-search"

    got = client.get(f"{base}/profile")
    assert got.status_code == 200
    body = got.json()
    assert body["exists"] is True and "Lars Beispiel" in body["markdown"]
    assert body["parsed"]["name"] == "Lars Beispiel"

    put = client.put(f"{base}/profile", json={"markdown": "# Profil\n\n## Name\nNeuer Name\n"})
    assert put.status_code == 200 and put.json()["parsed"]["name"] == "Neuer Name"
    assert (profile_home / "profile.md").read_text(encoding="utf-8").startswith("# Profil\n\n## Name\nNeuer Name")
    assert list((profile_home / "backups").glob("profile-*.md"))

    up = client.post(f"{base}/profile/cv?filename=cv.txt", content=CV_TEXT.encode("utf-8"),
                     headers={"content-type": "text/plain"})
    assert up.status_code == 200
    data = up.json()
    assert data["draft"].startswith("# Profil") and "Beispiel GmbH" in data["draft"]
    assert data["parsed"]["name"] == "Lars Beispiel"
    assert any("prüfen" in hint for hint in data["hints"])
    assert (profile_home / "cv" / "cv.txt").exists()
    assert (profile_home / "cv" / "cv.txt.txt").exists()

    bad = client.post(f"{base}/profile/cv?filename=cv.odt", content=b"x")
    assert bad.status_code == 400
    no_name = client.post(f"{base}/profile/cv", content=b"x")
    assert no_name.status_code == 400


def test_source_toggle_writes_config_with_backup(profile_home):
    module = load_plugin_api()
    client = make_client(module)
    base = "/api/plugins/hermes-job-search"
    res = client.post(base + "/sources/remoteok/enabled", json={"enabled": False})
    assert res.status_code == 200 and res.json()["enabled"] is False
    res = client.post(base + "/sources/arbeitsagentur/enabled", json={"enabled": False})
    assert res.status_code == 200
    overview = client.get(base + "/overview").json()
    assert overview["sources"]["remoteok"]["enabled"] is False
    assert overview["sources"]["arbeitsagentur"]["enabled"] is False
    import json
    raw = json.loads((profile_home / "config.json").read_text(encoding="utf-8"))
    assert raw["sources"]["remoteok"]["enabled"] is False
    assert list((profile_home / "backups").glob("config-*.json"))
    assert (profile_home / "config.json").stat().st_mode & 0o777 == 0o600
    bad = client.post(base + "/sources/greenhouse/enabled", json={"enabled": False})
    assert bad.status_code == 400


def test_documents_endpoint_generates_resume_and_letter_on_demand(profile_home):
    module = load_plugin_api()
    store = Store(profile_home / "state.db")
    jid = store.upsert_job({
        "source": "greenhouse", "source_id": "9", "url": "https://x/9", "title": "Data Engineer",
        "company": "Acme", "description": "Python dbt Airflow",
    })["id"]
    jid2 = store.upsert_job({
        "source": "greenhouse", "source_id": "10", "url": "https://x/10", "title": "Data Engineer",
        "company": "Beta", "description": "Python dbt. Bitte Anschreiben beilegen.",
    })["id"]
    store.close()
    client = make_client(module)
    base = "/api/plugins/hermes-job-search"

    assert client.get(f"{base}/job/{jid}").json()["cover_letter_requested"] is False
    assert client.get(f"{base}/job/{jid2}").json()["cover_letter_requested"] is True

    res = client.post(f"{base}/job/{jid}/documents", json={})
    assert res.status_code == 200
    body = res.json()
    assert body["resume"]["pdf"].endswith("resume.pdf")
    assert body["cover_letter"] is None and body["cover_letter_requested"] is False

    body2 = client.post(f"{base}/job/{jid2}/documents", json={}).json()
    assert body2["cover_letter"]["pdf"].endswith("cover_letter.pdf")

    forced = client.post(f"{base}/job/{jid}/documents", json={"cover_letter": True}).json()
    assert forced["cover_letter"]["md"].endswith("cover_letter.md")
    assert client.post(f"{base}/job/missing/documents", json={}).status_code == 404
