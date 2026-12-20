from __future__ import annotations

from datetime import date

from hermes_job_search.documents import (
    generate_documents,
    markdown_to_html,
    markdown_to_lines,
    minimal_pdf,
    render_cover_letter_markdown,
    render_resume_markdown,
    select_bullets,
)
from hermes_job_search.profile import load_profile
from hermes_job_search.store import Store


def setup_job(home):
    store = Store(home / "state.db")
    jid = store.upsert_job({
        "source": "greenhouse", "source_id": "1", "url": "https://x/1",
        "title": "Senior Data Engineer", "company": "Acme", "location": "Hamburg",
        "description": "We need Python, Kubernetes and dbt. You will run Airflow pipelines.",
    })["id"]
    return store, jid


def test_bullet_selection_prefers_overlap(profile_home):
    profile = load_profile(profile_home)
    chosen = select_bullets(profile, "Kubernetes deployments needed")
    assert chosen and "Kubernetes" in chosen[0][1]
    assert len(chosen) <= 5


def test_resume_uses_only_profile_facts(profile_home):
    profile = load_profile(profile_home)
    job = {"title": "Senior Data Engineer", "company": "Acme",
           "description": "Python dbt Kubernetes"}
    md = render_resume_markdown(job, profile)
    assert md.startswith("# Lars Beispiel")
    assert "Zielrolle:** Senior Data Engineer — Acme" in md
    assert "## Erfahrung" not in md  # German heading used
    assert "## Berufserfahrung" in md
    assert "Kubernetes-Deployments" in md
    assert "Universität X" in md
    assert "Jahre" not in md


def test_cover_letter_mentions_role_company_and_signs(profile_home):
    profile = load_profile(profile_home)
    job = {"title": "Senior Data Engineer", "company": "Acme", "location": "Hamburg",
           "description": "Python, dbt, Kubernetes"}
    md = render_cover_letter_markdown(job, profile, today=date(2026, 12, 20))
    assert "Betreff: Bewerbung als Senior Data Engineer" in md
    assert "Acme" in md
    assert "20.12.2026" in md
    assert "Mit freundlichen Grüßen" in md
    assert "Lars Beispiel" in md
    assert any(s in md for s in ("Python", "Kubernetes", "dbt"))
    assert "Jahre" not in md


def test_html_is_self_contained(profile_home):
    profile = load_profile(profile_home)
    md = render_resume_markdown({"title": "Data Engineer", "company": "Acme"}, profile)
    html = markdown_to_html("Lebenslauf", md)
    assert html.startswith("<!doctype html>")
    assert "<h1>Lars Beispiel</h1>" in html
    assert "<style>" in html and "http" not in html.split("</style>")[0]
    assert "<ul>" in html and "<li>" in html


def test_minimal_pdf_structure():
    pdf = minimal_pdf(markdown_to_lines("# Titel\n\n**fett** und normal\n- Punkt"))
    assert pdf.startswith(b"%PDF-1.4")
    assert pdf.rstrip().endswith(b"%%EOF")
    assert b"/Type /Pages" in pdf and b"/Count 1" in pdf
    assert b"1000000000" not in pdf  # offsets computed
    assert pdf.count(b"endobj") >= 5


def test_minimal_pdf_wraps_long_text_without_error():
    pdf = minimal_pdf([("wort " * 400, False)])
    assert pdf.count(b"/Type /Page ") >= 1
    assert b"/Count" in pdf


def test_generate_documents_writes_md_html_pdf(profile_home):
    store, jid = setup_job(profile_home)
    result = generate_documents(profile_home, store, jid)
    assert result["cover_letter_requested"] is False and result["cover_letter"] is None
    result = generate_documents(profile_home, store, jid, cover_letter=True)
    for name in ("resume", "cover_letter"):
        for ext in ("md", "html", "pdf"):
            path = result[name][ext]
            assert path.endswith(f".{ext}")
            data = open(path, "rb").read()
            assert len(data) > 50
    assert open(result["resume"]["pdf"], "rb").read().startswith(b"%PDF")
    assert "Acme" in open(result["resume"]["md"], encoding="utf-8").read()
    assert result["language"] == "de"
    store.close()


def test_english_documents_use_english_labels(profile_home):
    profile = load_profile(profile_home)
    job = {"title": "Senior Data Engineer", "company": "Acme", "location": "Hamburg",
           "description": "Python dbt Kubernetes"}
    resume = render_resume_markdown(job, profile, language="en")
    assert "Target role:** Senior Data Engineer — Acme" in resume
    assert "## Skills" in resume and "## Experience" in resume and "## Education" in resume
    assert "## Kenntnisse" not in resume and "## Berufserfahrung" not in resume
    letter = render_cover_letter_markdown(job, profile, today=date(2026, 12, 20), language="en")
    assert "Subject: Application for Senior Data Engineer" in letter
    assert "Dear Hiring Manager," in letter and "Kind regards" in letter
    assert "Mit freundlichen Grüßen" not in letter
    html = markdown_to_html("Resume", resume, language="en")
    assert '<html lang="en">' in html


def test_document_language_defaults_to_config_and_accepts_override(profile_home):
    import json
    cfg_path = profile_home / "config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8")) if cfg_path.exists() else {}
    cfg.setdefault("documents", {})["language"] = "en"
    cfg_path.write_text(json.dumps(cfg), encoding="utf-8")
    store, jid = setup_job(profile_home)
    from_config = generate_documents(profile_home, store, jid)
    assert from_config["language"] == "en"
    assert "## Skills" in open(from_config["resume"]["md"], encoding="utf-8").read()
    override = generate_documents(profile_home, store, jid, language="de")
    assert override["language"] == "de"
    assert "## Kenntnisse" in open(override["resume"]["md"], encoding="utf-8").read()
    assert generate_documents(profile_home, store, jid, language="xx")["language"] == "de"
    store.close()


def test_cover_letter_only_when_posting_asks_for_it(profile_home):
    from hermes_job_search.documents import cover_letter_requested

    store, jid = setup_job(profile_home)
    assert cover_letter_requested(store.get_job(jid)) is False
    job = store.get_job(jid)
    job["description"] = "Bitte senden Sie uns Lebenslauf und Anschreiben."
    assert cover_letter_requested(job) is True
    store.conn.execute("UPDATE jobs SET description = ? WHERE id = ?", (job["description"], jid))
    store.conn.commit()
    result = generate_documents(profile_home, store, jid)
    assert result["cover_letter_requested"] is True
    assert result["cover_letter"] and result["cover_letter"]["pdf"].endswith("cover_letter.pdf")
    # explicit False skips the letter even when requested
    assert generate_documents(profile_home, store, jid, cover_letter=False)["cover_letter"] is None
    # English wording
    assert cover_letter_requested({"title": "Dev", "description": "Please attach a cover letter."}) is True
    assert cover_letter_requested({"title": "Dev", "description": "Ein Anschreiben ist nicht nötig."}) is False
    store.close()
