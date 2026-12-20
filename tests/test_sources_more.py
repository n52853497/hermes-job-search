from __future__ import annotations

import json

from conftest import SAMPLE_PROFILE

from hermes_job_search import scan as scan_mod
from hermes_job_search.config import load_config
from hermes_job_search.profile import parse_profile
from hermes_job_search.scan import run_scan
from hermes_job_search.sources import (
    arbeitnow,
    himalayas,
    jobicy,
    personio,
    recruitee,
    remoteok,
    remotive,
    smartrecruiters,
    themuse,
    weworkremotely,
)
from hermes_job_search.store import Store

WWR_RSS = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0" xmlns:remoteok="https://remoteok.com/xmlns">
<channel><title>WWr</title>
<item>
  <title>Acme Inc: Senior Data Engineer</title>
  <region>Anywhere in the World</region>
  <link>https://weworkremotely.com/remote-jobs/acme-senior-data-engineer</link>
  <guid>wwr-1</guid>
  <pubDate>Mon, 15 Dec 2026 10:00:00 +0000</pubDate>
  <description>&lt;p&gt;Python and dbt&lt;/p&gt;</description>
</item>
</channel></rss>"""

PERSONIO_XML = """<?xml version="1.0" encoding="UTF-8"?>
<workzag-jobs>
  <position>
    <id>123</id>
    <name>Data Engineer</name>
    <office>Berlin</office>
    <createdAt>2026-12-01</createdAt>
    <jobDescription>Build pipelines</jobDescription>
  </position>
</workzag-jobs>"""


def test_arbeitnow_maps_and_pages():
    pages = {
        "https://www.arbeitnow.com/api/job-board-api": {
            "data": [{"slug": "a1", "url": "https://www.arbeitnow.com/jobs/a1", "title": "Data Engineer",
                      "company_name": "Acme", "location": "Berlin", "remote": False,
                      "created_at": 1767225600, "description": "<p>Python</p>"}],
            "links": {"next": "https://www.arbeitnow.com/api/job-board-api?page=2"},
        },
    }

    def fetch(url, headers=None, timeout=25):
        return pages[url]

    jobs = arbeitnow.search(config={"max_pages": 1}, fetch=fetch)
    assert len(jobs) == 1
    assert jobs[0]["source"] == "arbeitnow" and jobs[0]["source_id"] == "a1"
    assert jobs[0]["title"] == "Data Engineer" and jobs[0]["company"] == "Acme"
    assert jobs[0]["posted_at"] == "2026-01-01"
    assert "Python" in jobs[0]["description"]


def test_remoteok_skips_notice_and_maps_salary():
    def fetch(url, headers=None, timeout=25):
        assert url == remoteok.API
        return [
            {"legal": "notice"},
            {"id": "42", "position": "Data Engineer", "company": "Acme", "url": "https://remoteok.com/42",
             "location": "Worldwide", "epoch": 1767225600, "salary_min": 100000, "salary_max": 140000,
             "description": "<p>dbt</p>"},
        ]

    jobs = remoteok.search(fetch=fetch)
    assert len(jobs) == 1
    job = jobs[0]
    assert job["remote"] is True and job["company"] == "Acme"
    assert job["posted_at"] == "2026-01-01"
    assert "100000" in job["salary"] and "140000" in job["salary"]


def test_remotive_jobicy_himalayas_themuse_mapping():
    def remotive_fetch(url, headers=None, timeout=25):
        assert "remotive.com" in url
        return {"jobs": [{"id": 7, "url": "https://remotive.com/7", "title": "Platform Engineer",
                          "company_name": "Acme", "candidate_required_location": "Europe",
                          "publication_date": "2026-12-03T09:00:00", "salary": "EUR 70k", "description": "<p>x</p>"}]}

    r = remotive.search(fetch=remotive_fetch)
    assert r[0]["source"] == "remotive" and r[0]["remote"] is True and r[0]["posted_at"] == "2026-12-03"

    def jobicy_fetch(url, headers=None, timeout=25):
        return {"jobs": [{"id": 9, "url": "https://jobicy.com/9", "jobTitle": "Data Engineer",
                          "companyName": "Acme", "jobGeo": "Anywhere", "pubDate": "2026-12-04 08:00:00",
                          "jobDescription": "<p>dbt</p>", "annualSalaryMin": 90000, "annualSalaryMax": 110000,
                          "salaryCurrency": "USD"}]}

    j = jobicy.search(fetch=jobicy_fetch)
    assert j[0]["title"] == "Data Engineer" and j[0]["posted_at"] == "2026-12-04" and "USD" in j[0]["salary"]

    def himalayas_fetch(url, headers=None, timeout=25):
        return {"jobs": [{"guid": "h1", "title": "Data Engineer", "companyName": "Acme",
                          "locationRestrictions": ["Germany"], "applicationLink": "https://himalayas.app/h1",
                          "pubDate": "2026-12-05T00:00:00Z", "description": "<p>Python</p>"}]}

    h = himalayas.search(fetch=himalayas_fetch)
    assert h[0]["location"] == "Germany" and h[0]["remote"] is True and h[0]["posted_at"] == "2026-12-05"

    def muse_fetch(url, headers=None, timeout=25):
        assert "page=1" in url
        return {"results": [{"id": 3, "name": "Platform Engineer", "company": {"name": "Acme"},
                             "locations": [{"name": "Berlin"}], "publication_date": "2026-12-06T10:00:00Z",
                             "refs": {"landing_page": "https://themuse.com/3"}, "contents": "<p>Docker</p>"}]}

    m = themuse.search(config={"pages": 1}, fetch=muse_fetch)
    assert m[0]["source"] == "themuse" and m[0]["location"] == "Berlin" and m[0]["url"].startswith("https://themuse.com/3")


def test_weworkremotely_parses_rss():
    jobs = weworkremotely.search(config={"feeds": ["https://weworkremotely.com/remote-jobs.rss"]},
                                 fetch=lambda url: WWR_RSS)
    assert len(jobs) == 1
    assert jobs[0]["company"] == "Acme Inc" and jobs[0]["title"] == "Senior Data Engineer"
    assert jobs[0]["posted_at"] == "2026-12-15" and jobs[0]["remote"] is True
    assert jobs[0]["location"] == "Anywhere in the World"


def test_personio_parses_xml():
    jobs = personio.search("acme", fetch=lambda url: PERSONIO_XML)
    assert jobs[0]["source"] == "personio" and jobs[0]["source_id"] == "123"
    assert jobs[0]["url"] == "https://acme.jobs.personio.de/job/123"
    assert jobs[0]["location"] == "Berlin"


def test_smartrecruiters_and_recruitee_mapping():
    sr = smartrecruiters.search("acme", fetch=lambda url: {"content": [{
        "id": "p1", "name": "Data Engineer", "ref": "https://api.smartrecruiters.com/v1/p1",
        "company": {"name": "Acme"}, "location": {"city": "Berlin", "country": "de", "remote": False},
        "releasedDate": "2026-12-02T08:00:00Z"}]})
    assert sr[0]["source_id"] == "p1" and sr[0]["location"] == "Berlin, de"
    assert sr[0]["posted_at"] == "2026-12-02" and sr[0]["remote"] is False

    rc = recruitee.search("acme", fetch=lambda url: {"offers": [{
        "id": 5, "title": "Data Engineer", "company_name": "Acme", "location": "Berlin",
        "remote": True, "careers_url": "https://acme.recruitee.com/o/5", "created_at": "2026-12-03T07:00:00Z",
        "description": "<p>dbt</p>", "requirements": "<p>Python</p>"}]})
    assert rc[0]["source_id"] == "5" and rc[0]["remote"] is True and "Python" in rc[0]["description"]


def _write_config(home, **sources):
    cfg = load_config(home)
    cfg["sources"].update(sources)
    (home / "config.json").write_text(json.dumps(cfg), encoding="utf-8")


def test_profile_remote_and_hybrid_are_separate(profile_home):
    parsed = parse_profile(SAMPLE_PROFILE)
    assert parsed.remote_ok is True and parsed.hybrid_ok is False
    text = SAMPLE_PROFILE.replace("- remote: ja", "- remote: ja\n- hybrid: ja")
    assert parse_profile(text).hybrid_ok is True
    hybrid_only = SAMPLE_PROFILE.replace("- remote: ja", "- remote: hybrid")
    parsed2 = parse_profile(hybrid_only)
    assert parsed2.hybrid_ok is True and parsed2.remote_ok is False
    off = SAMPLE_PROFILE.replace("- remote: ja", "- remote: hybrid\n- hybrid: nein")
    assert parse_profile(off).hybrid_ok is False


def test_scan_aggregators_record_variants(profile_home):
    home = profile_home
    _write_config(home, arbeitnow={"enabled": False}, remotive={"enabled": False},
                  jobicy={"enabled": False}, weworkremotely={"enabled": False},
                  themuse={"enabled": False}, himalayas={"enabled": False},
                  remoteok={"enabled": True})

    def fetch(url, headers=None, timeout=25):
        assert url == remoteok.API
        return [{"id": "1", "position": "Data Engineer", "company": "Acme",
                 "url": "https://remoteok.com/1", "location": "Worldwide", "description": "<p>dbt</p>"},
                {"id": "2", "position": "Sales Manager", "company": "Acme",
                 "url": "https://remoteok.com/2", "description": "<p>Sales</p>"}]

    report = run_scan(home, only="remoteok", fetch=fetch)
    assert report["sources"]["remoteok"]["found"] == 1
    assert report["sources"]["remoteok"]["filtered"] == 1
    assert report["new"] == 1

    # Same posting on another board -> no second job, recorded as a variant.
    with Store(home / "state.db") as store:
        result = store.upsert_job({"source": "remotive", "source_id": "77", "url": "https://remotive.com/77",
                                   "title": "Data Engineer (m/w/d)", "company": "Acme", "location": "Europe",
                                   "remote": True, "posted_at": "2026-12-02", "salary": "", "description": "dbt"})
        assert result["created"] is False and result["duplicate"] is True and result["variant"] is True
        assert store.count_jobs() == 1
        job = store.get_job(result["id"])
        assert job["variants"][0]["source"] == "remotive"
        assert job["variants"][0]["url"] == "https://remotive.com/77"
        listed = store.list_jobs()[0]
        assert listed["variant_count"] == 1
        assert store.stats()["variants"] == 1
    assert scan_mod.run_scan is not None
