from __future__ import annotations

import sys
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SAMPLE_PROFILE = """# Profil

## Name
Lars Beispiel

## Kontakt
- E-Mail: lars@example.invalid
- Ort: Hamburg

## Rollen
- data engineer
- platform engineer

## Skills
- Programmiersprachen: Python, SQL, TypeScript
- Infrastruktur: Docker, Kubernetes, Terraform
- Daten: PostgreSQL, dbt, Airflow

## Standorte
- Hamburg
- remote: ja
- umkreis: 50

## Ausschluss
- Sales

## Zusammenfassung
Data Engineer mit Schwerpunkt auf Pipelines und Plattformen.

## Erfahrung
### Senior Data Engineer — Beispiel GmbH (2021–2024)
- Pipelines mit dbt und Airflow für ein Data Warehouse gebaut
- Kubernetes-Deployments für interne Services verantwortet

### Data Engineer — Andere AG (2018–2021)
- PostgreSQL-Schemas und ETL-Jobs betreut

## Ausbildung
- M.Sc. Informatik, Universität X (2018)

## Sprachen
- Deutsch (Muttersprache)
- Englisch (fließend)
"""


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every test gets its own JOB_SEARCH_HOME."""
    monkeypatch.setenv("JOB_SEARCH_HOME", str(tmp_path))
    return tmp_path


@pytest.fixture(autouse=True)
def no_real_network(monkeypatch):
    """Tests must never reach the internet."""
    def guarded(*args, **kwargs):
        raise AssertionError("real network access attempted in test")

    monkeypatch.setattr(urllib.request, "urlopen", guarded)


@pytest.fixture
def profile_home(home):
    (home / "profile.md").write_text(SAMPLE_PROFILE, encoding="utf-8")
    return home


def greenhouse_payload(*jobs):
    return {"jobs": list(jobs)}


def gh_job(job_id, title, company="Acme", location="Berlin", content="<p>Python and dbt</p>"):
    return {
        "id": job_id,
        "title": title,
        "absolute_url": f"https://boards.example/{job_id}",
        "updated_at": "2026-12-01T10:00:00-05:00",
        "location": {"name": location},
        "company_name": company,
        "content": content.replace("<", "&lt;").replace(">", "&gt;"),
    }


def ashby_job(job_id, title, org="Ramp", location="New York", remote=False, plain="Python Kubernetes"):
    return {
        "id": job_id,
        "title": title,
        "location": location,
        "isRemote": remote,
        "publishedAt": "2026-12-02T08:00:00Z",
        "jobUrl": f"https://jobs.ashbyhq.com/{org}/{job_id}",
        "descriptionPlain": plain,
        "compensation": {"compensationTierSummary": "$150K – $200K"},
    }


def lever_job(job_id, title, company="leverdemo", location="Remote", plain="TypeScript and Docker"):
    return {
        "id": job_id,
        "text": title,
        "hostedUrl": f"https://jobs.lever.co/{company}/{job_id}",
        "createdAt": 1700000000000,
        "categories": {"location": location},
        "descriptionPlain": plain,
        "lists": [{"text": "Requirements", "content": "<li>Python</li><li>SQL</li>"}],
    }


def ba_item(ref, title="Softwareentwickler Python", company="VBG", ort="Hamburg", remote=False):
    return {
        "referenznummer": ref,
        "stellenangebotsTitel": title,
        "firma": company,
        "stellenlokationen": [{"adresse": {"ort": ort}}],
        "homeofficemoeglich": remote,
        "datumErsteVeroeffentlichung": "2026-12-10",
        "gehaltsspanneVon": 50000,
        "gehaltsspanneBis": 65000,
        "externeURL": "",
    }
