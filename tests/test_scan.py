from __future__ import annotations

from conftest import ashby_job, ba_item, gh_job, greenhouse_payload

from hermes_job_search import scan as scan_mod
from hermes_job_search.config import load_config
from hermes_job_search.scan import run_scan
from hermes_job_search.sources.base import SourceError
from hermes_job_search.store import Store


def write_config(home, **sources):
    import json

    cfg = load_config(home)
    cfg["sources"].update(sources)
    # Keep the default-on aggregators out of these board-focused tests.
    for key in ("arbeitnow", "remoteok", "remotive", "jobicy", "weworkremotely", "themuse",
                "himalayas", "smartrecruiters", "personio", "recruitee"):
        if key not in sources:
            cfg["sources"][key] = {"enabled": False} if not isinstance(cfg["sources"].get(key), list) else []
    (home / "config.json").write_text(json.dumps(cfg), encoding="utf-8")


def test_scan_stores_filters_and_scores(profile_home):
    home = profile_home
    write_config(home, greenhouse=["acme"], ashby=["Ramp"])

    payloads = {
        "greenhouse": greenhouse_payload(
            gh_job(1, "Data Engineer", content="<p>Python dbt Airflow</p>"),
            gh_job(2, "Account Executive", content="<p>Sales</p>"),
        ),
        "ashby": {"jobs": [ashby_job("a1", "Platform Engineer")]},
    }

    def fetch(url, headers=None, timeout=25):
        if "greenhouse" in url:
            return payloads["greenhouse"]
        if "ashby" in url:
            return payloads["ashby"]
        raise AssertionError(url)

    report = run_scan(home, fetch=fetch)
    assert report["new"] == 2
    assert report["sources"]["greenhouse"]["filtered"] == 1
    assert report["sources"]["greenhouse"]["new"] == 1
    assert report["sources"]["ashby"]["new"] == 1
    assert report["errors"] == []
    assert report["scored"] == 2

    with Store(home / "state.db") as store:
        assert store.count_jobs() == 2
        jobs = store.list_jobs(min_score=1.0)
        assert all(j["score"] is not None for j in jobs)
        assert all(j["scorer"] == "rules" for j in jobs)
        assert store.get_meta("last_scan")["new"] == 2

    again = run_scan(home, fetch=fetch)
    assert again["new"] == 0
    assert again["scored"] == 0
    assert again["sources"]["greenhouse"]["new"] == 0


def test_scan_records_source_error_and_continues(profile_home):
    home = profile_home
    write_config(home, greenhouse=["broken", "acme"], ashby=[], lever=[])

    def fetch(url, headers=None, timeout=25):
        if "/broken/" in url:
            raise SourceError("HTTP 404 für broken")
        return greenhouse_payload(gh_job(1, "Data Engineer"))

    report = run_scan(home, fetch=fetch)
    assert report["new"] == 1
    assert any("broken" in e for e in report["errors"])
    assert report["sources"]["greenhouse"]["found"] == 1


def test_scan_only_one_source(profile_home):
    home = profile_home
    write_config(home, greenhouse=["acme"], ashby=["Ramp"])
    calls = []

    def fetch(url, headers=None, timeout=25):
        calls.append(url)
        if "greenhouse" in url:
            return greenhouse_payload(gh_job(1, "Data Engineer"))
        return {"jobs": [ashby_job("a1", "Platform Engineer")]}

    report = run_scan(home, only="ashby", fetch=fetch)
    assert list(report["sources"]) == ["ashby"]
    assert all("ashby" in url for url in calls)


def test_scan_arbeitsagentur_detail_is_fetched_for_new_jobs(profile_home):
    home = profile_home
    write_config(home, greenhouse=[], ashby=[], lever=[], arbeitsagentur={
        "enabled": True, "was": ["Python"], "wo": "Hamburg", "fetch_details": True})

    def fetch(url, headers=None, timeout=25):
        if "/pc/v6/jobs" in url:
            return {"ergebnisliste": [ba_item("R1"),
                                      ba_item("R2", title="Backend Python Developer", company="Andere AG")],
                    "maxErgebnisse": 2}
        raise AssertionError(url)

    def detail_fetch(url, headers=None, timeout=25):
        assert "/pc/v4/jobdetails/" in url
        return {"stellenangebotsBeschreibung": "<p>Python und SQL</p>"}

    report = run_scan(home, fetch=fetch, detail_fetch=detail_fetch)
    assert report["new"] == 2
    assert report["detail_fetches"] == 2
    with Store(home / "state.db") as store:
        row = store.get_job(store.list_jobs()[0]["id"])
        assert "Python und SQL" in row["description"]

    # Second run: nothing new, no extra detail calls.
    calls = []

    def detail_fetch2(url, headers=None, timeout=25):
        calls.append(url)
        return {}

    run_scan(home, fetch=fetch, detail_fetch=detail_fetch2)
    assert calls == []


def test_scan_without_profile_keeps_all_titles(home):
    write_config(home, greenhouse=["acme"], ashby=[], lever=[])

    def fetch(url, headers=None, timeout=25):
        return greenhouse_payload(gh_job(1, "Account Executive"), gh_job(2, "Data Engineer"))

    report = run_scan(home, fetch=fetch)
    assert report["sources"]["greenhouse"]["filtered"] == 0
    assert report["new"] == 2


def test_scan_workers_do_not_leak_open_stores(profile_home):
    home = profile_home
    write_config(home, greenhouse=["acme"], ashby=[], lever=[])
    run_scan(home, fetch=lambda url, **kw: greenhouse_payload(gh_job(1, "Data Engineer")))
    store = Store(home / "state.db")
    try:
        assert store.count_jobs() == 1
    finally:
        store.close()
    assert scan_mod.score_unscored is not None


def test_scan_fetches_details_for_every_new_ba_job(profile_home):
    home = profile_home
    write_config(home, greenhouse=[], ashby=[], lever=[], arbeitsagentur={
        "enabled": True, "was": ["Python"], "wo": "Hamburg", "fetch_details": True, "size": 100})

    def fetch(url, headers=None, timeout=25):
        assert "/pc/v6/jobs" in url
        return {"ergebnisliste": [ba_item(f"R{i}", title=f"Python Developer {i}") for i in range(30)],
                "maxErgebnisse": 30}

    details = []

    def detail_fetch(url, headers=None, timeout=25):
        details.append(url)
        return {"stellenangebotsBeschreibung": "<p>Python SQL Docker Kubernetes Spring Boot Angular React</p>"}

    report = run_scan(home, fetch=fetch, detail_fetch=detail_fetch)
    assert report["new"] == 30
    assert report["detail_fetches"] == 30 and len(details) == 30
    with Store(home / "state.db") as store:
        row = store.get_job(store.list_jobs()[0]["id"])
        assert "Kubernetes" in row["description"]
        assert "Skill-Treffer" in str(row.get("reasons") or "")
        assert row["score"] >= 2.5
