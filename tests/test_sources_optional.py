from __future__ import annotations

import pytest

from hermes_job_search.sources import adzuna, freehire, jsearch
from hermes_job_search.sources.base import SourceError


class Profile:
    roles = ["Softwareentwickler"]
    locations = ["Berlin"]


def test_freehire_search_and_detail_use_public_api():
    seen = []

    def fetch(url, headers=None, timeout=25):
        seen.append(url)
        if "/jobs/search" in url:
            assert "cities=Berlin" in url and "q=Softwareentwickler" in url
            return {"data": [{
                "public_slug": "senior-java-dev-acme",
                "title": "Senior Java Developer", "company": "Acme",
                "location": "Berlin, Germany", "work_mode": "remote",
                "url": "https://acme.example/apply", "posted_at": "2026-12-18T10:00:00Z",
                "description": "<p>Java Spring Boot SQL</p>", "skills": ["java", "spring"],
            }], "meta": {"total": 1}}

        assert "/jobs/senior-java-dev-acme" in url
        return {"data": {"description": "<p>Vollständiger Text Java SQL</p>"}}

    jobs = freehire.search(Profile(), {"limit": 10}, fetch=fetch)
    assert len(jobs) == 1
    job = jobs[0]
    assert job["source"] == "freehire" and job["source_id"] == "senior-java-dev-acme"
    assert job["remote"] is True and job["company"] == "Acme"
    assert "Java" in job["description"] and "Skills: java, spring" in job["description"]
    text = freehire.detail("senior-java-dev-acme", fetch=fetch)
    assert "Vollständiger Text" in text and "<p>" not in text


def test_adzuna_needs_keys_and_hides_them_in_errors():
    with pytest.raises(SourceError, match="app_id/app_key fehlen"):
        adzuna.search(Profile(), {"enabled": True}, fetch=lambda *a, **k: {})

    def bad_fetch(url, headers=None, timeout=25):
        raise SourceError(f"HTTP 401 für {url}")

    with pytest.raises(SourceError) as exc:
        adzuna.search(Profile(), {"app_id": "id123", "app_key": "secret999"}, fetch=bad_fetch)
    assert "secret999" not in str(exc.value)


def test_adzuna_search_maps_results():
    calls = []

    def fetch(url, headers=None, timeout=25):
        calls.append(url)
        assert "app_id=id123" in url and "what=Softwareentwickler" in url
        assert "where=Berlin" in url and "distance=30" in url
        return {"results": [{
            "id": "123", "title": "Java Entwickler", "redirect_url": "https://adzuna/1",
            "company": {"display_name": "Acme"}, "location": {"display_name": "Berlin"},
            "created": "2026-12-19T09:00:00Z", "description": "Java <b>SQL</b>",
        }]}

    jobs = adzuna.search(Profile(), {"app_id": "id123", "app_key": "k", "wo": "Berlin"}, fetch=fetch)
    assert len(jobs) == 1 and jobs[0]["source"] == "adzuna"
    assert jobs[0]["company"] == "Acme" and jobs[0]["location"] == "Berlin"
    assert jobs[0]["posted_at"] == "2026-12-19"
    assert "SQL" in jobs[0]["description"] and "<b>" not in jobs[0]["description"]


def test_jsearch_needs_key_and_sets_host_headers():
    with pytest.raises(SourceError, match="api_key fehlt"):
        jsearch.search(Profile(), {"enabled": True}, fetch=lambda *a, **k: {})

    seen = {}

    def fetch(url, headers=None, timeout=25):
        seen["url"] = url
        seen["headers"] = headers or {}
        return {"data": {"jobs": [{
            "job_id": "abc", "job_title": "Java Entwickler", "employer_name": "Acme",
            "job_city": "Berlin", "job_country": "DE", "job_is_remote": False,
            "job_apply_link": "https://x/abc", "job_posted_at_datetime_utc": "2026-12-19T00:00:00Z",
            "job_description": "Java SQL",
        }], "cursor": "next"}}

    jobs = jsearch.search(Profile(), {"api_key": "KEY", "host": "rapidapi", "query": "Java"},
                          fetch=fetch)
    assert "jsearch.p.rapidapi.com/search-v2" in seen["url"]
    assert seen["headers"]["X-RapidAPI-Key"] == "KEY"
    assert "query=Java+in+Berlin" in seen["url"]
    assert jobs[0]["source"] == "jsearch" and jobs[0]["location"] == "Berlin, DE"

    # legacy list envelope and job_location fallback still parse
    legacy = jsearch.search(Profile(), {"api_key": "KEY", "host": "openwebninja"},
                            fetch=lambda url, headers=None, timeout=25: {"data": [{
                                "job_id": "old", "job_title": "Dev", "employer_name": "X",
                                "job_location": "Hamburg", "job_apply_link": "https://x/old",
                            }]})
    assert legacy[0]["location"] == "Hamburg"

    with pytest.raises(SourceError, match="data.jobs"):
        jsearch.search(Profile(), {"api_key": "KEY", "host": "openwebninja"},
                       fetch=lambda url, headers=None, timeout=25: {"data": {}})
