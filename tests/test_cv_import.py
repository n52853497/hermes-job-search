from __future__ import annotations

import shutil
import zipfile
from pathlib import Path

import pytest

from hermes_job_search.cv_import import (
    cv_markdown,
    draft_from_text,
    extract_cv_text,
    parse_cv,
    store_and_draft,
    write_profile,
)
from hermes_job_search.documents import minimal_pdf
from hermes_job_search.profile import load_profile, parse_profile

SAMPLE_CV = """\
Lars Beispiel
lars@example.invalid · +49 40 1234567 · Hamburg
linkedin.com/in/larsbeispiel

Profil
Data Engineer mit acht Jahren Erfahrung in Pipelines und Plattformen.

Berufserfahrung
Senior Data Engineer — Beispiel GmbH                     2021 – 2024
• Pipelines mit dbt und Airflow für ein Data Warehouse gebaut
• Kubernetes-Deployments für interne Services verantwortet

Data Engineer — Andere AG                                2018 – 2021
• PostgreSQL-Schemas und ETL-Jobs betreut

Kenntnisse
Programmiersprachen: Python, SQL, TypeScript
Infrastruktur: Docker, Kubernetes, Terraform

Ausbildung
M.Sc. Informatik, Universität X (2018)

Sprachen
Deutsch (Muttersprache)
Englisch (fließend)
"""


def test_parse_cv_extracts_contact_roles_skills_and_experience():
    data = parse_cv(SAMPLE_CV)
    assert data["name"] == "Lars Beispiel"
    assert data["contact"]["E-Mail"] == "lars@example.invalid"
    assert data["contact"]["Ort"] == "Hamburg"
    assert "linkedin.com/in/larsbeispiel" in data["contact"]["LinkedIn"]
    assert "senior data engineer" in data["roles"]
    assert "data engineer" in data["roles"]
    assert any("Python" in s for s in data["skills"])
    assert any("Docker" in s for s in data["skills"])
    assert [e["title"] for e in data["experience"]] == ["Senior Data Engineer", "Data Engineer"]
    assert data["experience"][0]["company"] == "Beispiel GmbH"
    assert data["experience"][0]["period"] == "2021–2024"
    assert len(data["experience"][0]["bullets"]) == 2
    assert data["education"] == ["M.Sc. Informatik, Universität X (2018)"]
    assert "Deutsch (Muttersprache)" in data["languages"]


def test_cv_markdown_roundtrips_through_profile_parser():
    data = parse_cv(SAMPLE_CV)
    markdown = cv_markdown(data)
    profile = parse_profile(markdown)
    assert profile.name == "Lars Beispiel"
    assert "senior data engineer" in profile.roles
    assert "Python" in profile.skills and "Kubernetes" in profile.skills
    assert profile.contact.get("E-Mail") == "lars@example.invalid"
    assert len(profile.experience) == 2
    assert profile.experience[0].title == "Senior Data Engineer"
    assert profile.experience[0].company == "Beispiel GmbH"
    assert profile.experience[0].period == "2021–2024"
    assert profile.experience[0].bullets[0].startswith("Pipelines mit dbt")
    assert profile.summary.startswith("Data Engineer mit acht Jahren")
    assert profile.education == ["M.Sc. Informatik, Universität X (2018)"]
    assert profile.locations == ["Hamburg"]


def test_draft_hints_flag_missing_fields():
    result = draft_from_text("Irgendein Text ohne Struktur.")
    assert any("Name" in hint for hint in result["hints"])
    assert any("Rollen" in hint for hint in result["hints"])
    assert result["draft"].startswith("# Profil")


def test_store_and_draft_saves_cv_and_text(home):
    result = store_and_draft(home, "Lebenslauf Lars.pdf.txt", SAMPLE_CV.encode("utf-8"))
    saved = Path(result["saved"])
    assert saved.exists() and saved.parent == home / "cv"
    text_path = Path(result["text_path"])
    assert text_path.read_text(encoding="utf-8") == SAMPLE_CV.strip()
    assert "Lars Beispiel" in result["draft"]


def test_store_and_draft_rejects_unsupported_and_oversize(home):
    with pytest.raises(ValueError, match="unsupported file type"):
        store_and_draft(home, "cv.odt", b"PK\x03\x04")
    with pytest.raises(ValueError, match="too large"):
        store_and_draft(home, "cv.txt", b"x" * (10 * 1024 * 1024 + 1))


def test_store_and_draft_rejects_invalid_docx(home):
    with pytest.raises(ValueError, match="invalid .docx"):
        store_and_draft(home, "cv.docx", b"not a zip")
    assert not (home / "cv" / "cv.docx").exists()


def test_docx_text_extraction(home):
    docx = home / "cv.docx"
    xml = (
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
        "<w:p><w:r><w:t>Lars Beispiel</w:t></w:r></w:p>"
        "<w:p><w:r><w:t>Berufserfahrung</w:t></w:r></w:p>"
        "</w:body></w:document>"
    )
    with zipfile.ZipFile(docx, "w") as zf:
        zf.writestr("word/document.xml", xml)
    assert extract_cv_text(docx) == "Lars Beispiel\nBerufserfahrung"


@pytest.mark.skipif(shutil.which("pdftotext") is None, reason="pdftotext not installed")
def test_pdf_cv_is_extracted(home):
    pdf = home / "cv.pdf"
    lines = [(SAMPLE_CV.splitlines()[0], True)] + [(line, False) for line in SAMPLE_CV.splitlines()[1:]]
    pdf.write_bytes(minimal_pdf(lines))
    result = store_and_draft(home, "cv.pdf", pdf.read_bytes())
    assert "Lars Beispiel" in result["draft"]
    assert "Python" in result["draft"]
    assert "Beispiel GmbH" in result["draft"]


def test_write_profile_backs_up_previous_version(profile_home):
    before = (profile_home / "profile.md").read_text(encoding="utf-8")
    written = write_profile(profile_home, "# Profil\n\n## Name\nNeuer Name\n")
    assert written["path"] == str(profile_home / "profile.md")
    assert Path(written["backup"]).read_text(encoding="utf-8") == before
    assert load_profile(profile_home).name == "Neuer Name"


def test_write_profile_rejects_empty(home):
    with pytest.raises(ValueError, match="empty profile"):
        write_profile(home, "   \n")


def test_month_ranges_wrapped_lines_and_sprachen_label():
    text = (
        "Erika Musterfrau\n"
        "Softwareentwicklerin · Java · Angular\n"
        "erika@example.invalid · Berlin\n\n"
        "KURZPROFIL\n"
        "Entwicklerin mit Erfahrung in\n"
        "der Full-Stack-Entwicklung.\n\n"
        "BERUFSERFAHRUNG\n"
        "Entwicklerin · Beispiel GmbH, Berlin                          Mai 2024 – heute\n"
        "   Weiterentwicklung einer Anwendung mit Codeerstellung, Code-Review, Tests und Refactoring\n"
        "   im Entwicklungsalltag\n"
        "   Unit-Tests (JUnit) und Integrationstests in\n"
        "   Frontend und Backend\n"
        "Technologien: Java, Spring Boot, PostgreSQL, Kubernetes\n"
        "Softwareentwicklerin · Andere AG, Berlin                      Juni 2018 – Dez. 2023\n"
        "   REST-\n"
        "   APIs, Microservices\n\n"
        "KENNTNISSE\n"
        "Sehr gute Kenntnisse       Java, TypeScript, Angular,\n"
        "                           PostgreSQL, AWS\n"
        "Grundkenntnisse            Python, React\n"
        "Sprachen                   Deutsch (Muttersprache), Englisch (fließend)\n"
    )
    data = parse_cv(text)
    assert data["roles"][0] == "softwareentwicklerin"
    assert data["summary"] == "Entwicklerin mit Erfahrung in der Full-Stack-Entwicklung."
    assert [e["period"] for e in data["experience"]] == ["Mai 2024–heute", "Juni 2018–Dez. 2023"]
    assert data["experience"][0]["company"] == "Beispiel GmbH, Berlin"
    assert data["experience"][0]["bullets"][0].endswith("im Entwicklungsalltag")
    assert data["experience"][0]["bullets"][1] == "Unit-Tests (JUnit) und Integrationstests in Frontend und Backend"
    assert data["experience"][1]["bullets"][0] == "REST-APIs, Microservices"
    assert data["skills"] == [
        "Sehr gute Kenntnisse: Java, TypeScript, Angular, PostgreSQL, AWS",
        "Grundkenntnisse: Python, React",
    ]
    assert data["languages"] == ["Deutsch (Muttersprache)", "Englisch (fließend)"]
