# Vorprüfung — hermes-job-search

Stand: 2026-12-20. Quellen: GitHub-API/Web-Extract, Live-Abfragen der Job-Quellen,
Suchen auf GitHub.

## Was es schon gibt

- **career-ops** (career-ops-hq/career-ops): JavaScript, MIT, ~89.500 ★, letzter Stand
  aktiv. AI-Jobsearch-Agent über Markdown-Prompts (`modes/`), `scan.mjs`-Scans,
  1–5-Scoring gegen CV, Tracker `tracker.mjs`, strikte Trennung System-/User-Layer,
  „Dateien sind kanonisch, SQLite nur Index“ (#918).
- **Dossier** (AienTech/dossier): TypeScript/Next.js/Prisma, AGPL-3.0, ~6.200 ★.
  Self-hosted Job-App mit Portal-Definitionen (JSON), Tracker, Dashboard, Desktop-App.
- **Hermes-Ökosystem:** `starMagic/career-ops-hermes` (~8 ★) existiert als Hermes-Plugin
  rund um career-ops; kein bekanntes Plugin, das zusätzlich einen Dashboard-Tab mit
  deutschem Quellen-Mix (BA) und eigenem Tracker unter demselben Namen liefert.
- GitHub-Suche: `hermes-job-search` ist als Repo-Name frei (im eigenen Konto nicht belegt);
  `job-search-agent`, `jobsniper` sind anderweitig belegt.

Ehrliches Urteil: Kein neues Thema, aber ein engerer Winkel mit Platz: agent-native
Hermes-Tools **plus** Dashboard-Tab, deutschsprachiger Quellen-Mix inklusive
Bundesagentur (opt-in), Tracker mit Wiedervorlagen und Dokumente nur aus Profil-Fakten.
Kein Fork — eigener Code.

## Datenquellen

| Quelle | Schnittstelle | Auth | Lizenz/AGB | Stand |
|---|---|---|---|---|
| Greenhouse | `GET https://boards-api.greenhouse.io/v1/boards/<token>/jobs?content=true` | keine | öffentliche Board-API | live geprüft: Stripe 741 Jobs, Felder id/title/absolute_url/location/content |
| Ashby | `GET https://api.ashbyhq.com/posting-api/job-board/<org>?includeCompensation=true` | keine | öffentliche Board-API | live geprüft: Ramp 183 Jobs, isRemote, compensation |
| Lever | `GET https://api.lever.co/v0/postings/<company>?mode=json` | keine | öffentliche Board-API | live geprüft: leverdemo |
| Bundesagentur | `GET https://rest.arbeitsagentur.de/jobboerse/jobsuche-service/pc/v6/jobs` (Header `X-API-Key`) und `pc/v4/jobdetails/<base64url>` | öffentlicher Client-Key | **inoffiziell**, AGB schließen Automatisierung aus; kein offizieller API | live geprüft 2026-12-20: 168 Treffer „Softwareentwickler“/Hamburg 25 km, Detailtext ok → nur opt-in ausliefern |

Datenlizenzen: alle Quellen sind öffentlich lesbare Stellenanzeigen; wir speichern
nur lokal für eine Person. Kein Weiterverkauf, keine Massenweitergabe.

## Machbarkeit (geprüft, nicht angenommen)

- **PDF ohne Browser:** Python-Umgebung hat kein weasyprint/playwright/puppeteer.
  → eigener minimaler Text-PDF-Writer (Helvetica, A4, mehrseitig, Latin-1) plus
  druckbares HTML. Test prüft `%PDF`-Header, Seitenobjekte, `%%EOF`.
- **Kein YAML-Parser** in der Python-3.14-Umgebung → Profil = Markdown, Config = JSON.
- **Kein pytest global** → eigenes `.venv` über `uv`, wie bei `hermes-live-clipper`.
- **Plugin-Lader:** Verzeichnis mit `plugin.yaml` + `__init__.py`, `def register(ctx)` mit
  `ctx.register_tool(...)`; Dashboard-Tab über `dashboard/manifest.json` (relativer `api`-Pfad).
  Beides gegen den Hermes-Checkout geprüft (`plugins_loader.py`, `web_server_dashboard.py`).

## Namen (5 Vorschläge, nicht markenrechtlich geprüft)

1. `hermes-job-search` — ★ Voreinstellung, beschreibt Plugin-Rolle; im eigenen Konto frei.
2. `jobpilot-hermes` — klarer Zweck, Hermes-Bezug.
3. `stellenfinder` — deutsch, Suchmaschinen-tauglich.
4. `bewerbungs-agent` — deutsch, betont den Agent-Charakter.
5. `jobshelf` — kurz, eigenständig.

Websuche/Domain-Abfrage für 2–5 nicht durchgeführt; „frei“ gilt nur für GitHub-Suche.

## Kosten der Verteilung

Keine Store-Gebühren, keine Signatur. GitHub public = 0 €; ein privates Repo wäre möglich.

## Offene Entscheidungen für Lars

- Repo anlegen/pushen (public) — externer Schreibzugriff.
- Lizenz bestätigen (Vorschlag MIT).
- Abnahme 1 der Spec (Fragen mit ★ in `SPEC.md`).
