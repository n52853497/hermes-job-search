from __future__ import annotations

import pytest
from conftest import ashby_job, ba_item, gh_job, greenhouse_payload, lever_job

from hermes_job_search.sources import arbeitsagentur, ashby, greenhouse, lever
from hermes_job_search.sources.base import SourceError, clean_description, http_json


def catcher(payload):
    calls = []

    def fetch(url, headers=None, timeout=25):
        calls.append((url, headers or {}))
        return payload

    fetch.calls = calls
    return fetch


def test_greenhouse_maps_fields_and_strips_html():
    payload = greenhouse_payload(
        gh_job(1, "Data Engineer", content="<p>Python &amp; dbt</p><ul><li>Airflow</li></ul>"))
    fetch = catcher(payload)
    jobs = greenhouse.search("acme", None, {"max_jobs_per_board": 10}, fetch=fetch)
    assert len(jobs) == 1
    job = jobs[0]
    assert job["source"] == "greenhouse"
    assert job["source_id"] == "1"
    assert job["company"] == "Acme"
    assert job["location"] == "Berlin"
    assert job["url"] == "https://boards.example/1"
    assert job["posted_at"] == "2026-12-01"
    assert "Python & dbt" in job["description"]
    assert "<" not in job["description"]
    assert "Airflow" in job["description"]
    assert fetch.calls[0][0].endswith("/v1/boards/acme/jobs?content=true")


def test_greenhouse_respects_limit_and_rejects_odd_payload():
    fetch = catcher(greenhouse_payload(*[gh_job(i, f"Role {i}") for i in range(5)]))
    jobs = greenhouse.search("acme", None, {"max_jobs_per_board": 2}, fetch=fetch)
    assert len(jobs) == 2
    with pytest.raises(SourceError):
        greenhouse.search("acme", None, {}, fetch=catcher({"unexpected": True}))


def test_ashby_maps_remote_compensation_and_date():
    fetch = catcher({"jobs": [ashby_job("a1", "Platform Engineer", remote=True)]})
    jobs = ashby.search("ramp", None, {}, fetch=fetch)
    job = jobs[0]
    assert job["source"] == "ashby"
    assert job["remote"] is True
    assert job["posted_at"] == "2026-12-02"
    assert "$150K" in job["salary"]
    assert job["url"] == "https://jobs.ashbyhq.com/Ramp/a1"
    assert "Kubernetes" in job["description"]
    assert "includeCompensation=true" in fetch.calls[0][0]


def test_lever_maps_categories_lists_and_timestamp():
    fetch = catcher([lever_job("l1", "Backend Engineer")])
    jobs = lever.search("leverdemo", None, {}, fetch=fetch)
    job = jobs[0]
    assert job["source"] == "lever"
    assert job["location"] == "Remote"
    assert job["posted_at"] == "2023-11-14"
    assert "TypeScript and Docker" in job["description"]
    assert "Requirements" in job["description"]
    assert "SQL" in job["description"]
    with pytest.raises(SourceError):
        lever.search("x", None, {}, fetch=catcher({"not": "a list"}))


def test_lever_salary_text():
    raw = lever_job("l2", "X")
    raw["salaryRange"] = {"min": 40000, "max": 50000, "currency": "EUR", "interval": "per-year-salary"}
    jobs = lever.search("leverdemo", None, {}, fetch=catcher([raw]))
    assert "EUR 40000–50000" in jobs[0]["salary"]


def test_arbeitsagentur_search_maps_items_and_stops_on_last_page():
    payload = {"ergebnisliste": [ba_item("R1"), ba_item("R2", remote=True)], "maxErgebnisse": 2}
    fetch = catcher(payload)
    jobs = arbeitsagentur.search({"was": ["Python"], "wo": "Hamburg", "umkreis": 25}, None, {}, fetch=fetch)
    assert len(jobs) == 2
    assert jobs[0]["source_id"] == "R1"
    assert jobs[0]["company"] == "VBG"
    assert jobs[0]["location"] == "Hamburg"
    assert jobs[0]["remote"] is False
    assert jobs[1]["remote"] is True
    assert jobs[0]["salary"] == "EUR 50000–65000"
    assert jobs[0]["url"] == "https://www.arbeitsagentur.de/jobsuche/jobdetail/R1"
    url, headers = fetch.calls[0]
    assert "/pc/v6/jobs?" in url and "was=Python" in url and "umkreis=25" in url and "wo=Hamburg" in url
    assert headers["X-API-Key"]
    assert len(fetch.calls) == 1  # stopped: 2 results == maxErgebnisse


def test_arbeitsagentur_paginates_until_short_page():
    pages = [
        {"ergebnisliste": [ba_item("A")], "maxErgebnisse": 3},
        {"ergebnisliste": [], "maxErgebnisse": 3},
    ]
    calls = []

    def fetch(url, headers=None, timeout=25):
        calls.append(url)
        return pages[len(calls) - 1]

    jobs = arbeitsagentur.search({"was": ["Python"], "size": 1, "max_pages": 5}, None, {}, fetch=fetch)
    assert [j["source_id"] for j in jobs] == ["A"]
    assert len(calls) == 2
    assert "page=2" in calls[1]


def test_arbeitsagentur_requires_keyword():
    with pytest.raises(SourceError):
        arbeitsagentur.search({"was": []}, None, {}, fetch=catcher({}))


def test_arbeitsagentur_detail_uses_base64url_without_padding():
    fetch = catcher({"stellenangebotsBeschreibung": "<p>Sie entwickeln Software.</p>"})
    text = arbeitsagentur.detail("14225-bd47408367b7e698-S", fetch=fetch)
    assert text == "Sie entwickeln Software."
    url, headers = fetch.calls[0]
    token = url.rsplit("/", 1)[-1]
    assert "=" not in token and "+" not in token and "/" not in token
    assert url.startswith(arbeitsagentur.BASE + "/pc/v4/jobdetails/")
    assert headers["X-API-Key"]


def test_clean_description_keeps_line_breaks_and_unescapes():
    text = clean_description("&lt;p&gt;Line one&lt;/p&gt;&lt;p&gt;Line two&lt;/p&gt;")
    assert text.splitlines() == ["Line one", "Line two"]


def test_http_json_wraps_errors_without_leaking(monkeypatch):
    import urllib.error

    def boom(*args, **kwargs):
        raise urllib.error.URLError("offline")

    monkeypatch.setattr("urllib.request.urlopen", boom)
    with pytest.raises(SourceError) as exc:
        http_json("https://example.invalid/x")
    assert "offline" in str(exc.value)
