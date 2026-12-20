from __future__ import annotations

import json
from pathlib import Path

from hermes_job_search import plugin
from hermes_job_search.store import Store

ROOT = Path(__file__).resolve().parents[1]


class FakeCtx:
    def __init__(self):
        self.tools = {}

    def register_tool(self, *, name, toolset, schema, handler, description=""):
        self.tools[name] = {"toolset": toolset, "schema": schema, "handler": handler,
                            "description": description}


def registered(profile_home):
    ctx = FakeCtx()
    plugin.register(ctx)
    return ctx


def call(ctx, name, **params):
    return json.loads(ctx.tools[name]["handler"](params))


def test_register_declares_declared_tools():
    ctx = FakeCtx()
    plugin.register(ctx)
    declared = []
    in_tools = False
    for line in (ROOT / "plugin.yaml").read_text(encoding="utf-8").splitlines():
        if line.startswith("provides_tools:"):
            in_tools = True
            continue
        if in_tools and line.strip().startswith("- "):
            declared.append(line.strip()[2:])
        elif in_tools and line.strip():
            break
    assert sorted(ctx.tools) == sorted(declared)
    assert len(ctx.tools) == 8
    for entry in ctx.tools.values():
        assert entry["toolset"] == "job_search"
        assert entry["schema"]["parameters"]["type"] == "object"
        assert callable(entry["handler"])


def test_profile_init_and_read(profile_home):
    ctx = registered(profile_home)
    result = call(ctx, "job_search_profile")
    assert result["ok"] is True
    assert result["profile"]["name"] == "Lars Beispiel"
    assert result["profile"]["roles"] == ["data engineer", "platform engineer"]


def test_profile_init_creates_template_in_empty_home(home):
    ctx = registered(home)
    first = call(ctx, "job_search_profile")
    assert first["ok"] is False and "init=true" in first["error"]
    created = call(ctx, "job_search_profile", init=True)
    assert created["ok"] is True
    assert (home / "profile.md").exists()
    again = call(ctx, "job_search_profile", init=True)
    assert again["ok"] is True  # existing file is never overwritten
    assert call(ctx, "job_search_profile")["profile"]["name"] == "Vor- und Nachname"


def test_track_score_jobs_and_document_flow(profile_home):
    ctx = registered(profile_home)
    store = Store(profile_home / "state.db")
    jid = store.upsert_job({
        "source": "greenhouse", "source_id": "1", "url": "https://x/1", "title": "Data Engineer",
        "company": "Acme", "location": "Hamburg", "description": "Python dbt Airflow",
    })["id"]
    store.close()

    scored = call(ctx, "job_search_score", job_id=jid)
    assert scored["ok"] and scored["score"] >= 3.5

    listed = call(ctx, "job_search_jobs", min_score=1.0)
    assert listed["count"] == 1 and listed["jobs"][0]["id"] == jid

    detail = call(ctx, "job_search_get_job", job_id=jid)
    assert detail["ok"] and "Python" in detail["job"]["description"]

    tracked = call(ctx, "job_search_track", job_id=jid, status="applied")
    assert tracked["application"]["status"] == "applied"
    assert tracked["application"]["next_followup_at"]

    status = call(ctx, "job_search_status")
    assert status["applications"] == 1 and status["profile"] is True

    docs = call(ctx, "job_search_document", job_id=jid)
    assert docs["ok"] and Path(docs["resume"]["pdf"]).exists()

    agent_score = call(ctx, "job_search_score", job_id=jid, score=4.5, reasons=["starker Match"])
    assert agent_score["job"]["scorer"] == "agent" and agent_score["job"]["score"] == 4.5


def test_invalid_inputs_return_clean_errors(profile_home):
    ctx = registered(profile_home)
    assert call(ctx, "job_search_get_job", job_id="nope")["ok"] is False
    assert call(ctx, "job_search_document", job_id="nope")["ok"] is False
    assert call(ctx, "job_search_track", job_id="nope")["ok"] is False
    assert call(ctx, "job_search_score", job_id="nope")["ok"] is False
    bad_score = call(ctx, "job_search_score", job_id="nope", score=9)
    assert bad_score["ok"] is False


def test_scan_refuses_without_profile(home):
    ctx = registered(home)
    result = call(ctx, "job_search_scan")
    assert result["ok"] is False
    assert "Kein Profil" in result["error"]


CV_SAMPLE = """Lars Beispiel
lars@example.invalid · Hamburg

Berufserfahrung
Senior Data Engineer — Beispiel GmbH   2021 – 2024
- Pipelines mit dbt und Airflow gebaut

Kenntnisse
Programmiersprachen: Python, SQL
"""


def test_profile_tool_imports_cv_and_writes_markdown(profile_home, tmp_path):
    ctx = registered(profile_home)
    cv = tmp_path / "cv.txt"
    cv.write_text(CV_SAMPLE, encoding="utf-8")

    imported = call(ctx, "job_search_profile", cv_path=str(cv))
    assert imported["ok"] is True
    assert imported["saved"].endswith("profile.md")
    assert imported["backup"]
    assert "Beispiel GmbH" in (profile_home / "profile.md").read_text(encoding="utf-8")
    assert (profile_home / "cv" / "cv.txt").exists()

    draft_only = call(ctx, "job_search_profile", cv_path=str(cv), save=False)
    assert draft_only["ok"] is True and "draft" in draft_only

    written = call(ctx, "job_search_profile", markdown="# Profil\n\n## Name\nVon Hand\n")
    assert written["ok"] is True and written["name"] == "Von Hand"

    missing = call(ctx, "job_search_profile", cv_path=str(tmp_path / "gibtsnicht.txt"))
    assert missing["ok"] is False and "nicht gefunden" in missing["error"]
