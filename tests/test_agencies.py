from __future__ import annotations

from hermes_job_search.agencies import agency_reason, is_agency
from hermes_job_search.config import load_config
from hermes_job_search.scan import run_scan
from hermes_job_search.store import Store
from tests.test_dashboard_api import load_plugin_api, make_client


def _job(company="Acme GmbH", title="Data Engineer", description="Python SQL"):
    return {"company": company, "title": title, "description": description}


def test_agency_classifier_matches_staffing_and_recruiters_only():
    positives = [
        _job(company="PerZukunft Arbeitsvermittlung GmbH & Co. KG"),
        _job(company="Actief Personalmanagement GmbH Berlin"),
        _job(company="PAN Personalvermittlung & Beratung"),
        _job(company="MRP My Recruitment Partners Ltd."),
        _job(company="Hays AG"),
        _job(company="RADAS Jobbörse & Personalvermittlung GmbH"),
        _job(description="Für unseren Kunden ist die Stelle unbefristet zu besetzen."),
        _job(description="Die Einstellung erfolgt im Wege der Arbeitnehmerüberlassung."),
        _job(description="Unser Mandant, ein Softwarehaus, sucht Verstärkung."),
        _job(title="Softwareentwickler (Zeitarbeit)"),
    ]
    for job in positives:
        assert is_agency(job), job
        assert agency_reason(job)

    negatives = [
        _job(company="Zollsoft GmbH", description="Wir entwickeln Software für unsere Kunden."),
        _job(company="ICS - Informatik Consulting Systems GmbH"),
        _job(company="Berliner Wasserbetriebe", description="Wir suchen eine Anwendungsentwicklerin."),
        _job(company="BearingPoint GmbH", description="Beratung für mittelständische Unternehmen."),
        _job(company="VISION Consulting GmbH", description="Software für mittelständische Kunden."),
        _job(company="Acme GmbH", title="Senior Data Engineer", description="Python, dbt, Airflow."),
        _job(company="zeb", description="Die Stelle wird nicht im Rahmen einer Personalvermittlung besetzt."),
        _job(company="Acme GmbH", description="Feste Anstellung, keine Zeitarbeit."),
    ]
    for job in negatives:
        assert not is_agency(job), (job, agency_reason(job))


def _seed(store: Store, source_id: str, **fields) -> str:
    job = {"source": "arbeitsagentur", "source_id": source_id, "url": f"https://x/{source_id}",
           "title": "Data Engineer", "company": "Acme GmbH", "location": "Berlin",
           "description": "Python SQL", **fields}
    job_id = store.upsert_job(job)["id"]
    store.save_score(job_id, 3.5, "consider", ["passt"], [], "rules")
    return job_id


def test_list_jobs_and_api_toggle_exclude_agencies(profile_home):
    module = load_plugin_api()
    client = make_client(module)
    base = "/api/plugins/hermes-job-search"

    store = Store(profile_home / "state.db")
    direct = _seed(store, "1", company="Zollsoft GmbH")
    agency = _seed(store, "2", company="PerZukunft Arbeitsvermittlung GmbH & Co. KG",
                   title="Data Engineer Vermittlung")
    store.close()

    both = client.get(f"{base}/jobs").json()
    assert both["exclude_agencies"] is False
    assert {j["id"] for j in both["jobs"]} == {direct, agency}

    on = client.post(f"{base}/filters/agencies", json={"enabled": True})
    assert on.status_code == 200 and on.json()["exclude_agencies"] is True
    assert load_config(profile_home)["scan"]["exclude_agencies"] is True

    hidden = client.get(f"{base}/jobs").json()
    assert hidden["exclude_agencies"] is True
    assert [j["id"] for j in hidden["jobs"]] == [direct]
    assert client.get(f"{base}/filters").json()["exclude_agencies"] is True

    off = client.post(f"{base}/filters/agencies", json={"enabled": False})
    assert off.json()["exclude_agencies"] is False
    assert len(client.get(f"{base}/jobs").json()["jobs"]) == 2


def test_scan_skips_agency_postings_when_enabled(profile_home):
    home = profile_home
    cfg = load_config(home)
    for name in ("arbeitnow", "remotive", "jobicy", "weworkremotely", "themuse",
                 "himalayas", "remoteok", "freehire", "adzuna", "jsearch"):
        if isinstance(cfg["sources"].get(name), dict):
            cfg["sources"][name] = {"enabled": name == "remoteok"}
    cfg["scan"]["exclude_agencies"] = True
    import json
    (home / "config.json").write_text(json.dumps(cfg), encoding="utf-8")

    def fetch(url, headers=None, timeout=25):
        return [
            {"id": "1", "position": "Data Engineer", "company": "Zollsoft GmbH",
             "url": "https://remoteok.com/1", "description": "<p>Python</p>"},
            {"id": "2", "position": "Data Engineer", "company": "Personalvermittlung Meyer",
             "url": "https://remoteok.com/2", "description": "<p>Python</p>"},
        ]

    report = run_scan(home, only="remoteok", fetch=fetch)
    assert report["sources"]["remoteok"]["excluded_agencies"] == 1
    assert report["sources"]["remoteok"]["found"] == 1
    assert report["excluded_agencies"] == 1
    assert report["new"] == 1
    with Store(home / "state.db") as store:
        assert store.count_jobs() == 1
        assert store.list_jobs()[0]["company"] == "Zollsoft GmbH"
