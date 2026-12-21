from __future__ import annotations

from hermes_job_search.store import Store
from tests.test_dashboard_api import load_plugin_api, make_client


def _seed(store: Store, **fields):
    job = {"source": "arbeitsagentur", "source_id": "1", "url": "https://x/1",
           "title": "Data Engineer", "company": "Acme", "location": "Hamburg",
           "description": "Python SQL", **fields}
    job_id = store.upsert_job(job)["id"]
    store.save_score(job_id, 3.5, "consider", ["passt"], [], "rules")
    return job_id


def test_list_jobs_query_matches_company_title_location_and_description(profile_home):
    store = Store(profile_home / "state.db")
    a = _seed(store, company="Zollsoft GmbH", title="Java Entwickler")
    b = _seed(store, source_id="2", company="Other AG", title="Data Engineer",
              location="Potsdam", description="Spring Boot")
    store.close()

    store = Store(profile_home / "state.db")
    assert [r["id"] for r in store.list_jobs(query="zollsoft")] == [a]
    assert [r["id"] for r in store.list_jobs(query="Potsdam")] == [b]
    assert [r["id"] for r in store.list_jobs(query="Spring")] == [b]
    assert {r["id"] for r in store.list_jobs(query="java ent")} == {a}
    # LIKE wildcards in the query are matched literally
    assert store.list_jobs(query="%") == []
    assert store.list_jobs(query="   ") != []
    store.close()


def test_jobs_endpoint_q_and_retro_applied_date(profile_home):
    module = load_plugin_api()
    client = make_client(module)
    base = "/api/plugins/hermes-job-search"

    store = Store(profile_home / "state.db")
    jid = _seed(store, company="Zollsoft GmbH")
    other = _seed(store, source_id="2", company="Other AG")
    store.close()

    found = client.get(f"{base}/jobs?q=zollsoft").json()
    assert found["count"] == 1 and found["jobs"][0]["id"] == jid

    retro = client.post(f"{base}/track",
                        json={"job_id": jid, "status": "applied", "applied_at": "2026-11-01"})
    assert retro.status_code == 200
    app = retro.json()["application"]
    assert app["status"] == "applied"
    assert app["applied_at"] == "2026-11-01"
    assert app["next_followup_at"] == "2026-11-08"

    # updating an existing application with a retro date
    other_retro = client.post(f"{base}/track",
                              json={"job_id": other, "status": "saved"})
    app2 = other_retro.json()["application"]
    upd = client.post(f"{base}/track",
                      json={"application_id": app2["id"], "status": "applied",
                            "applied_at": "2026-10-15"})
    assert upd.json()["application"]["applied_at"] == "2026-10-15"
    assert upd.json()["application"]["next_followup_at"] == "2026-10-22"

    bad = client.post(f"{base}/track",
                      json={"job_id": other, "status": "applied", "applied_at": "15.10.2026"})
    assert bad.status_code == 400 and "YYYY-MM-DD" in bad.json()["detail"]
