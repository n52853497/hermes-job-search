from __future__ import annotations

from conftest import SAMPLE_PROFILE

from hermes_job_search.profile import TEMPLATE, parse_profile


def test_parse_sample_profile():
    p = parse_profile(SAMPLE_PROFILE)
    assert p.name == "Lars Beispiel"
    assert p.contact["E-Mail"] == "lars@example.invalid"
    assert p.roles == ["data engineer", "platform engineer"]
    assert "Python" in p.skills and "dbt" in p.skills and "Kubernetes" in p.skills
    assert p.skill_groups[0][0] == "Programmiersprachen"
    assert p.locations == ["Hamburg"]
    assert p.remote_ok is True
    assert p.radius_km == 50
    assert p.excluded == ["Sales"]
    assert len(p.experience) == 2
    first = p.experience[0]
    assert first.title == "Senior Data Engineer"
    assert first.company == "Beispiel GmbH"
    assert first.period == "2021–2024"
    assert len(first.bullets) == 2
    assert p.education == ["M.Sc. Informatik, Universität X (2018)"]
    assert len(p.languages) == 2
    assert "Pipelines" in p.summary


def test_template_parses_and_has_all_sections():
    p = parse_profile(TEMPLATE)
    assert p.name == "Vor- und Nachname"
    assert p.roles and p.skills and p.locations and p.experience
    assert p.remote_ok is True
    assert p.radius_km == 50


def test_english_headings_are_recognised():
    p = parse_profile("# Profile\n\n## Roles\n- backend engineer\n\n## Skills\n- Go, SQL\n")
    assert p.roles == ["backend engineer"]
    assert p.skills == ["Go", "SQL"]


def test_experience_context_pairs():
    p = parse_profile(SAMPLE_PROFILE)
    pairs = p.experience_bullets()
    assert pairs[0][0] == "Senior Data Engineer @ Beispiel GmbH"
    assert "Kubernetes-Deployments" in pairs[1][1]


def test_umkreis_center_is_explicit_or_first_location():
    p = parse_profile(SAMPLE_PROFILE)
    assert p.radius_km == 50 and p.radius_origin == "" and p.radius_center() == "Hamburg"
    q = parse_profile(SAMPLE_PROFILE.replace("- umkreis: 50", "- umkreis: 30 km um Berlin"))
    assert q.radius_km == 30 and q.radius_origin == "Berlin" and q.radius_center() == "Berlin"
    r = parse_profile(SAMPLE_PROFILE.replace("- umkreis: 50", "- umkreis: 20 um Köln"))
    assert r.radius_origin == "Köln" and r.radius_center() == "Köln"
