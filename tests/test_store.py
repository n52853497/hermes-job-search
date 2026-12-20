from __future__ import annotations

from hermes_job_search.store import Store, job_fingerprint


def job(**over):
    base = {
        "source": "greenhouse", "source_id": "1", "url": "https://x/1", "title": "Data Engineer",
        "company": "Acme", "location": "Berlin", "remote": False, "posted_at": "2026-12-01",
        "salary": "", "description": "Python",
    }
    base.update(over)
    return base


def test_upsert_is_idempotent_and_merges_cross_source(tmp_path):
    store = Store(tmp_path / "state.db")
    first = store.upsert_job(job())
    assert first["created"] is True and first["duplicate"] is False
    again = store.upsert_job(job())
    assert again["created"] is False and again["duplicate"] is False
    other = store.upsert_job(job(source="ashby", source_id="zzz", url="https://x/other",
                                 description="Python Kubernetes"))
    assert other["created"] is False and other["duplicate"] is True
    assert store.count_jobs() == 1
    stored = store.get_job(first["id"])
    assert "Kubernetes" in stored["description"]  # longer description kept
    store.close()


def test_fingerprint_ignores_case_and_punctuation():
    assert job_fingerprint("Acme GmbH", "Data Engineer (m/w/d)") == job_fingerprint("acme gmbh", "Data Engineer")
    assert job_fingerprint("Acme GmbH", "Data Engineer (w/m/d)") == job_fingerprint("ACME GMBH", "data engineer")
    assert job_fingerprint("Acme GmbH", "Data Engineer (all genders)") == job_fingerprint("acme gmbh", "Data Engineer")


def test_save_score_and_list_filters(tmp_path):
    store = Store(tmp_path / "state.db")
    j1 = store.upsert_job(job())["id"]
    j2 = store.upsert_job(job(source_id="2", title="Sales Manager"))["id"]
    store.save_score(j1, 4.5, "apply", ["Titel passt"], ["kubernetes"], "rules")
    rows = store.list_jobs(min_score=4.0)
    assert [r["id"] for r in rows] == [j1]
    assert rows[0]["reasons"] == ["Titel passt"]
    assert rows[0]["gaps"] == ["kubernetes"]
    assert "description" not in rows[0]
    assert [r["id"] for r in store.list_jobs(unscored=True)] == [j2]
    assert [r["id"] for r in store.list_jobs(verdict="skip")] == []
    store.close()


def test_application_lifecycle_and_followups(tmp_path):
    store = Store(tmp_path / "state.db")
    jid = store.upsert_job(job())["id"]
    app = store.create_application(jid, status="saved")
    assert app["status"] == "saved" and app["next_followup_at"] is None

    app = store.update_application(app["id"], status="applied", notes="CV raus")
    assert app["applied_at"] and app["next_followup_at"]
    assert any(f["id"] == app["id"] for f in store.due_followups(on="2999-01-01"))
    assert not store.due_followups(on="2000-01-01")

    app = store.update_application(app["id"], status="rejected")
    assert app["next_followup_at"] is None
    assert store.due_followups(on="2999-01-01") == []

    stats = store.stats()
    assert stats["applications"] == 1 and stats["by_status"] == {"rejected": 1}
    store.close()


def test_application_validation(tmp_path):
    store = Store(tmp_path / "state.db")
    jid = store.upsert_job(job())["id"]
    try:
        store.create_application(jid, status="nonsense")
        raise AssertionError("expected ValueError")
    except ValueError as exc:
        assert "unknown status" in str(exc)
    try:
        store.create_application("missing")
        raise AssertionError("expected KeyError")
    except KeyError:
        pass
    store.close()


def test_meta_roundtrip(tmp_path):
    store = Store(tmp_path / "state.db")
    store.set_meta("last_scan", {"new": 3})
    assert store.get_meta("last_scan") == {"new": 3}
    assert store.get_meta("nope", "fallback") == "fallback"
    store.close()
