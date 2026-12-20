from __future__ import annotations

from conftest import SAMPLE_PROFILE

from hermes_job_search.profile import parse_profile
from hermes_job_search.suggestions import add_skills, missing_suggestions, role_families


def test_missing_suggestions_lists_routine_skills():
    profile = parse_profile(SAMPLE_PROFILE)
    keys = [s["key"] for s in missing_suggestions(profile)]
    assert "agile" in keys and "git" in keys and "requirements" in keys
    assert "microservices" in keys  # sample profile has no REST/microservice wording
    assert all(s["label"] and s["why"] for s in missing_suggestions(profile))


def test_missing_suggestions_respects_aliases_and_coverage():
    text = SAMPLE_PROFILE.replace("- Daten: PostgreSQL, dbt, Airflow",
                                  "- Daten: PostgreSQL, dbt, Airflow\n- Arbeitsweise: Agile, Scrum, Git")
    keys = [s["key"] for s in missing_suggestions(parse_profile(text))]
    assert "agile" not in keys and "git" not in keys


def test_add_skills_appends_once_and_parses():
    md, added = add_skills(SAMPLE_PROFILE, ["agile"])
    assert added == ["Agile", "Scrum", "Kanban"]
    assert "Agile" in parse_profile(md).skills
    again, added2 = add_skills(md, ["agile"])
    assert added2 == [] and again == md


def test_role_families():
    assert "softwareentwicklung" in role_families(["Softwareentwickler"])
    assert "data" in role_families(["data engineer"])


def test_api_suggestions_adds_and_backs_up(profile_home):
    import importlib.util
    import sys
    from pathlib import Path

    import pytest

    pytest.importorskip("fastapi")
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    path = Path(__file__).resolve().parents[1] / "dashboard" / "plugin_api.py"
    spec = importlib.util.spec_from_file_location("hermes_job_search_dashboard_api_s", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    app = FastAPI()
    app.include_router(module.router, prefix="/api/plugins/hermes-job-search")
    client = TestClient(app)
    base = "/api/plugins/hermes-job-search"
    got = client.get(base + "/profile").json()
    assert any(s["key"] == "agile" for s in got["suggestions"])
    res = client.post(base + "/profile/suggestions", json={"keys": ["agile"]})
    assert res.status_code == 200
    body = res.json()
    assert "Agile" in body["added"]
    assert all(s["key"] != "agile" for s in body["suggestions"])
    assert "Agile" in body["parsed"]["skills"]
    assert list((profile_home / "backups").glob("profile-*.md"))
