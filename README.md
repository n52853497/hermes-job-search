# hermes-job-search

Local-first job search as a Hermes plugin: scan public job sources, score postings
against a Markdown profile, track applications with follow-up reminders, and draft a
resume and cover letter from your own profile facts. Works as agent tools
(`job_search_*`), as a CLI, and as a dashboard tab.

Inspired by [career-ops](https://github.com/career-ops-hq/career-ops) (agent-native
job search with Markdown as source of truth) and [Dossier](https://github.com/AienTech/dossier)
(self-hosted job app with portal adapters and an application tracker). No code was
taken from Dossier (AGPL-3.0); all code here is original and MIT-licensed.

## What it does

- **Sources** — 17 platforms across three families (details under *Platforms* below):
  company boards Greenhouse, Ashby, Lever, SmartRecruiters, Personio, Recruitee
  (slugs in `config.json`); no-config aggregators Arbeitnow, Remote OK, Remotive,
  Jobicy, We Work Remotely, The Muse, Himalayas (on by default, `enabled: false`
  turns one off); optional Dossier-style sources FreeHire (keyless, on once enabled),
  Adzuna (`app_id` + `app_key`) and JSearch (`api_key`, Google for Jobs: LinkedIn,
  Indeed, Glassdoor, StepStone); and an opt-in Bundesagentur für Arbeit adapter.
  Boards and aggregators are filtered by title against your profile roles/skills.
- **Variants** — the same posting often appears on several boards, sometimes with a
  different title spelling (e.g. `(m/w/d)`). `job_fingerprint()` normalizes company +
  title (case, punctuation, gender markers) so all of them map to one job; every
  other board/URL is stored in `job_variants` and shown as „Varianten“ on the job
  (dashboard, `job_search_get_job`, `show`). Duplicates never inflate the list.
- **Scoring** — deterministic 1.0–5.0 baseline (half steps) from word-boundary
  matches against role, skills, location and exclusions, with a reason list and a
  skill-gap list. Generic wording in postings counts for the concrete CV skill via
  `SKILL_ALIASES` in `lexicon.py` (e.g. SQL/Datenbanken → PostgreSQL/MySQL,
  Schnittstellen/REST → REST-APIs, Git → GitLab), so they neither appear as false
  gaps nor miss the skill score. An agent may replace it with its own judgment; the score keeps
  `scorer: rules|agent` so the two never blur.
- **Tracker** — statuses `saved, draft, applied, interview, offer, rejected,
  withdrawn`, a follow-up date (auto-scheduled when you set `applied`), due
  follow-ups. The Jobs tab has a search box (company, title, location, source,
  description; server-side via `GET /jobs?q=`), and an expanded job offers
  "Bereits beworben nachtragen" with the actual application date
  (`applied_at` on `POST /track`, follow-up counted from that day) so
  applications sent earlier can be pulled into the tracker.
- **Agency filter (optional)** — checkbox *Ohne Vermittler/Zeitarbeit* in the Jobs tab
  (`scan.exclude_agencies` in `config.json`). It hides postings from staffing and
  recruiting agencies: company markers (Personalvermittlung, Arbeitsvermittlung,
  Zeitarbeit, Personalmanagement, Hays, Randstad, …) and unambiguous phrases in the
  description (Arbeitnehmerüberlassung, „Unser Mandant“, „Für unseren Kunden ist …“).
  Negations such as „nicht im Rahmen einer Personalvermittlung“ are ignored. When on,
  scans skip those postings (`excluded_agencies` in the scan report) and all listings
  hide them (`hermes-job-search list --all-agencies` overrides for one call).
- **Documents** — a tailored resume per posting, built only from
  `profile.md` facts: bullets are selected by overlap with the posting, never
  rewritten into new claims. A cover letter is added only when the posting asks for
  one (`documents.cover_letter_requested`: Anschreiben/Bewerbungsschreiben/
  Motivationsschreiben/cover letter; negations like "kein Anschreiben" count as no).
  Override per call (`cover_letter=true/false` on tool and dashboard, `--cover-letter`
  on the CLI). Dashboard: expand a job, click "Lebenslauf [ + Anschreiben] erzeugen";
  files land in `documents/<company>-<title>-<id>/<lang>/`. Output: Markdown,
  self-contained HTML and a text PDF.
- **Application drafts & sending (optional)** — the dashboard tab *Entwürfe* holds one
  draft per posting: tailored resume PDF, cover letter PDF (only when the posting asks
  for one), and an editable e-mail (recipient = the first address the posting names,
  subject and text built from profile facts only). Flow: create from a posting →
  edit → *Freigeben* → *Senden*; editing resets an approval to draft, and sending
  switches the tracker to `applied`. Draft cards start collapsed and open/close with
  *Öffnen*/*Schließen* in their header (new drafts open automatically). Sending needs a local `~/.hermes/job-search/smtp.json`
  (`host, port, username, password, from, starttls, ssl`, mode 600); it never lands in the
  repo or in error messages. Set it up in the *Entwürfe* tab under *E-Mail-Konto für den
  Versand* (write-only password fields, saved values are never shown again; *Verbindung
  testen* logs in without sending a mail). For Outlook.com/Hotmail personal accounts the
  password login is refused (`535 5.7.139 basic authentication is disabled`; app passwords
  are still Basic Auth). Use the sibling *Microsoft-OAuth (Entra-App)* block in the same
  tab: enter the public client id of an Entra app registration, start the device-code
  flow, confirm the code in the browser. Tokens live only in
  `~/.hermes/job-search/oauth.json` (mode 600, never returned by the API); the SMTP login
  then uses SASL XOAUTH2 with delegated scope `https://outlook.office.com/SMTP.Send` and
  `offline_access`. No client secret is needed (public client, *Allow public client
  flows* = Yes). The Entra app must include personal Microsoft accounts; its API
  permissions should include `SMTP.Send` under *Office 365 Exchange Online* when that
  entry is offered (the scope is also requested at sign-in). A personal Microsoft account
  usually opens the Microsoft Services tenant, which cannot register apps: register in an
  Entra tenant you control (a free Azure account creates one) and choose an account type
  that includes personal Microsoft accounts; the `consumers` authority still works for
  the personal sign-in. If the mailbox itself has
  `SmtpClientAuthentication is disabled`, no user-side switch exists; choose another
  sender. Graph `/me/sendMail` is deliberately not used for personal accounts: since
  mid-November 2026 it accepts `202` but messages are reported as silently dropped or
  rejected with `550 5.7.501 AS(130)` for Outlook.com/Hotmail. Setting *Nach Freigabe
  automatisch senden* (`drafts.auto_send_after_approve` in `config.json`) sends right
  after approval.
  Nothing is ever sent without the approve step, and sent drafts are frozen.
  Language is selectable (`de`/`en`): default from `config.json` (`documents.language`),
  overridable per call (`language=` on the tool, `--lang` on the CLI).
- **Interfaces** — 8 Hermes tools (`job_search_status`, `job_search_scan`,
  `job_search_jobs`, `job_search_get_job`, `job_search_score`, `job_search_track`,
  `job_search_profile`, `job_search_document`), CLI (`hermes-job-search …`) and a
  dashboard tab "Job Search" with a **Profil** tab: edit `profile.md` in the browser,
  save (validated, previous version backed up under `backups/`), or upload a CV
  (PDF/DOCX/TXT/MD) to draft the profile from it and review before saving.

## Data layout

Everything lives under `$JOB_SEARCH_HOME` (default `~/.hermes/job-search`):

```
profile.md      your facts — the source of truth, written by you or the agent
config.json     sources and scan settings (created on first use)
smtp.json       optional SMTP account for sending drafts (mode 600, password write-only)
oauth.json      optional Microsoft OAuth tokens (mode 600, tokens never in API output)
state.db        SQLite: jobs, scores, applications, job_variants, meta (derived index)
documents/      generated resumes and cover letters
cv/             uploaded CVs and their extracted text (<name>.txt)
backups/        previous versions of profile.md, config.json, smtp.json, oauth.json
```

`profile.md` is plain Markdown with the headings shown by
`hermes-job-search profile --init` (name, contact, roles, skills, locations,
exclusions, summary, experience, education, languages, projects). Under `## Standorte`
work mode is set explicitly: `- remote: ja|nein` (or `remote: hybrid`), `- hybrid: ja|nein`,
`- umkreis: 50 um Hamburg` (the city is the radius center; without it the first
location counts); the dashboard **Profil** tab has checkboxes for Remote/Hybrid and a
radius field labelled "km um <Stadt>" that writes those lines for you. Remote postings only count as a
location match when remote or hybrid is on. Nothing in it is
ever invented; scoring and documents read only what is there. A CV import drafts it
from the CV text by heuristics (contact, roles from job titles, skills, experience
entries, education, languages) and prints what it could not fill — review before
saving.

**Onboarding questions (`suggestions.py`).** A CV lists tools, not what a job
family expects every day. After a CV import (CLI response `suggestions`, dashboard
chips under the editor) the profile asks once about missing routine skills — agile
ways of working, Git, CI/CD, automated tests, microservices, requirements work,
ETL pipelines, chosen by role family. Nothing is added without your click; the
chosen label lands as a bullet under `## Skills` with a backup. `profile --interview`
asks the same questions on the terminal. Routine skills added this way also count
for gap detection, so postings stop showing them as gaps.

## Install (Hermes plugin)

```sh
uv venv .venv --python 3.11+
uv pip install --python .venv/bin/python -e ".[dev]"
ln -s "$PWD" ~/.hermes/plugins/hermes-job-search
hermes plugins list
```

Restart the gateway so the dashboard tab is picked up. Data never leaves the host
except the public job-source calls made by a scan.

## Configure

```sh
hermes-job-search profile --init   # writes a template profile.md
$EDITOR ~/.hermes/job-search/profile.md
```

`~/.hermes/job-search/config.json`:

```json
{
  "sources": {
    "greenhouse": ["stripe"],
    "ashby": ["ramp"],
    "lever": ["leverdemo"],
    "smartrecruiters": ["Bosch"],
    "personio": ["meinfirma"],
    "recruitee": ["meinefirma"],
    "arbeitnow": {"enabled": true, "max_pages": 2},
    "remoteok": {"enabled": true},
    "remotive": {"enabled": true},
    "jobicy": {"enabled": true, "count": 100},
    "weworkremotely": {"enabled": true},
    "themuse": {"enabled": false, "pages": 2},
    "himalayas": {"enabled": true, "count": 100},
    "arbeitsagentur": {"enabled": false, "was": [], "wo": "", "umkreis": 25}
  },
  "scan": {"title_filter": true, "exclude_agencies": false, "max_jobs_per_board": 200},
  "tracker": {"followup_days": 7},
  "documents": {"language": "de"}
}
```

Tokens are the board slugs in the public URLs: `boards.greenhouse.io/<token>`,
`jobs.ashbyhq.com/<org>`, `jobs.lever.co/<company>`, `jobs.smartrecruiters.com/<slug>`,
`<slug>.jobs.personio.de`, `<slug>.recruitee.com`.

### Platforms

| Platform | Kind | Needs | Notes |
|---|---|---|---|
| Greenhouse | board API | slug(s) | `sources.greenhouse` |
| Ashby | board API | slug(s) | `sources.ashby` |
| Lever | board API | slug(s) | `sources.lever` |
| SmartRecruiters | board API | slug(s) | `sources.smartrecruiters` |
| Personio | XML feed | slug(s) | `sources.personio` |
| Recruitee | board API | slug(s) | `sources.recruitee` |
| Arbeitnow | aggregator | – | German board, pages up to `max_pages` |
| Remote OK | aggregator | – | remote only |
| Remotive | aggregator | – | remote only |
| Jobicy | aggregator | – | remote only |
| We Work Remotely | RSS | – | remote only |
| The Muse | aggregator | – | off by default: Cloudflare blocks plain clients (403/404) |
| Himalayas | aggregator | – | remote only |
| FreeHire | aggregator | – (key optional) | optional, off by default; company career pages; `sources.freehire`, details fetched for new postings |
| Adzuna | aggregator | app_id + app_key | optional, off by default; free key at developer.adzuna.com; keys only in local `config.json` |
| JSearch | aggregator | api_key | optional, off by default; Google for Jobs (LinkedIn, Indeed, Glassdoor, StepStone); `host`: `openwebninja` or `rapidapi`; calls `/search-v2` (RapidAPI v5; `/search` answers 404), reads `data.jobs` (or legacy `data` list) |
| Bundesagentur für Arbeit | search API | opt-in | unofficial, see below |

All endpoints are public and unauthenticated; nothing is scraped. Adzuna and JSearch
are opt-in and stay silent until enabled with their keys in the local `config.json`
(never committed); missing keys show up as a scan error for that source only.
Keys are entered in the dashboard under *Scan → API-Schlüssel* (write-only password
fields, saved values are never shown again) or directly in
`~/.hermes/job-search/config.json`:

```json
{"sources": {
  "adzuna": {"enabled": true, "app_id": "…", "app_key": "…"},
  "jsearch": {"enabled": true, "api_key": "…", "host": "rapidapi"}
}}
```

The API (`GET /sources/credentials`, `POST /sources/{name}/keys`) only reports which
fields are set, never their values; writes keep `config.json` at mode 600 with a
timestamped backup under `backups/`. `host` selects `openwebninja` (openwebninja.com)
or `rapidapi` (JSearch on RapidAPI).
LinkedIn, Xing, StepStone and Indeed directly have no public API and are intentionally
not included.

## CLI

```sh
hermes-job-search profile                 # parsed profile facts
hermes-job-search profile --from-cv ~/Documents/cv.pdf   # draft profile.md from a CV (PDF/DOCX/TXT/MD)
hermes-job-search profile --interview  # ask for routine skills a CV omits (agile, git, CI/CD)
hermes-job-search scan [--source ashby]   # scan + score new postings
hermes-job-search list --min-score 4      # ranked postings
hermes-job-search show <job_id>
hermes-job-search score [<job_id>]
hermes-job-search track <job_id> --status applied --notes "..."
hermes-job-search track --application-id 3 --status interview
hermes-job-search followups               # due follow-ups
hermes-job-search document <job_id> --lang en   # resume + cover letter (md/html/pdf), language de|en
```

## Agent tools

All tools return compact JSON (`{"ok": true, ...}`) and never leak tracebacks.
Typical flow: `job_search_scan`, then `job_search_jobs min_score=4`, then
`job_search_get_job`, optionally `job_search_score` with your own 1–5 judgment and
reasons (`scorer=agent`), then `job_search_document`, then `job_search_track`.

## Bundesagentur für Arbeit

The adapter uses the endpoint behind the BA's own web search (`rest.arbeitsagentur.de`,
public client key) because the BA offers **no official API** and its terms of use do
not allow automated access. It is off by default, can break at any time, and is a
consent decision for the operator. Enable it in `config.json`
(`sources.arbeitsagentur.enabled: true`, `was` keywords and `wo` city). The `title_filter`
does not apply to this source; its own keyword search does. The search endpoint returns
only a teaser, so the full plain-text description is fetched automatically for **every**
new posting that passes the filter (no cap), before scoring. `hermes-job-search details`
backfills stored stubs later (e.g. after the detail endpoint was unreachable) and
rescores them.

## Tests

```sh
.venv/bin/python -m pytest -q
```

Tests never reach the network (an autouse fixture blocks `urllib.request.urlopen`)
and every test uses its own temporary `JOB_SEARCH_HOME`.

## Limits (v1)

- Sources are public search endpoints; no LinkedIn/Indeed/StepStone scraping.
- Scoring is keyword-based; no model call. An agent can refine any score.
- Documents are German-style single-column drafts; review before sending.
- No PDF rendering with fonts/tables beyond Helvetica text (keeps the PDF writer
  dependency-free); HTML is the print-friendly variant.

## License

MIT — see `LICENSE`.
