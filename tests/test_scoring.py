from __future__ import annotations

from conftest import SAMPLE_PROFILE

from hermes_job_search.profile import parse_profile
from hermes_job_search.scoring import score_job, verdict_for


def make_profile():
    return parse_profile(SAMPLE_PROFILE)


def test_strong_match_scores_apply():
    result = score_job({
        "title": "Senior Data Engineer",
        "company": "X",
        "location": "Hamburg",
        "remote": False,
        "description": "Python, SQL, dbt, Airflow, PostgreSQL, Docker, Kubernetes and Terraform",
    }, make_profile())
    assert result["score"] >= 4.0
    assert result["verdict"] == "apply"
    assert any("Titel passt" in r for r in result["reasons"])
    assert any("Skill-Treffer" in r for r in result["reasons"])
    assert "Standort passt" in " ".join(result["reasons"])
    assert result["gaps"] == []


def test_missing_role_and_skills_scores_low():
    result = score_job({
        "title": "Account Executive",
        "company": "X",
        "location": "London",
        "remote": False,
        "description": "Account pipeline management",
    }, make_profile())
    assert result["verdict"] == "skip"
    assert result["score"] <= 2.0
    assert "Keine Profilrolle" in " ".join(result["reasons"])


def test_excluded_term_forces_skip():
    result = score_job({
        "title": "Data Engineer Sales Support",
        "description": "Python SQL dbt Airflow",
    }, make_profile())
    assert result["score"] == 1.0
    assert result["verdict"] == "skip"
    assert any("Ausschlussbegriff" in r for r in result["reasons"])


def test_role_in_body_gets_half_credit_and_gaps_are_named():
    result = score_job({
        "title": "Engineer",
        "description": "You will work as a data engineer with Rust and Kafka",
    }, make_profile())
    assert any("Rolle im Text" in r for r in result["reasons"])
    assert "rust" in result["gaps"] and "kafka" in result["gaps"]
    assert "python" not in result["gaps"]  # covered by profile skill


def test_remote_counts_as_location_match():
    result = score_job({"title": "Data Engineer", "description": "Python", "remote": True},
                       make_profile())
    assert "Posting ist remote" in " ".join(result["reasons"])


def test_score_is_half_step_and_bounded():
    for description in ("", "Python", "Python SQL dbt Airflow PostgreSQL Docker Kubernetes Terraform"):
        result = score_job({"title": "Data Engineer", "description": description}, make_profile())
        assert 1.0 <= result["score"] <= 5.0
        assert abs(result["score"] * 2 - round(result["score"] * 2)) < 1e-9


def test_verdict_thresholds():
    assert verdict_for(4.0) == "apply"
    assert verdict_for(3.0) == "consider"
    assert verdict_for(2.5) == "skip"


def test_word_boundaries_avoid_false_skill_hits():
    profile = make_profile()
    result = score_job({"title": "Data Engineer", "description": "We use RUST and GO"}, profile)
    assert "SQL" not in [g for g in result["gaps"]]  # gap list uses lexicon, not profile
    assert any("Rolle" in r for r in result["reasons"])


def test_generic_terms_match_cv_skills_without_fake_gaps():
    from conftest import SAMPLE_PROFILE

    from hermes_job_search.profile import parse_profile
    from hermes_job_search.scoring import score_job

    text = SAMPLE_PROFILE.replace(
        "- Programmiersprachen: Python, SQL, TypeScript",
        "- Programmiersprachen: Python, TypeScript\n- Datenbanken: MySQL\n- Schnittstellen: REST-APIs",
    )
    profile = parse_profile(text)
    job = {"title": "Backend Developer", "location": "Hamburg", "remote": False,
           "description": "SQL, Datenbanken und Schnittstellen gestalten"}
    result = score_job(job, profile)
    assert "PostgreSQL" in " ".join(result["reasons"])
    assert "REST-APIs" in " ".join(result["reasons"])
    assert "sql" not in result["gaps"]
    assert "datenbanken" not in result["gaps"]
    assert "schnittstellen" not in result["gaps"]
