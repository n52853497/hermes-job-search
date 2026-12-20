# Spec hermes-job-search

Status: ABGENOMMEN 2026-12-20 @ 31b166e52634   <!-- Abnahme 1 durch Lars; Entscheidungen: Doc-Sprache de/en wählbar, Versand v2 Option a (SMTP + Bestätigungs-Gate), Q1–Q4 siehe unten -->

## Für wen und wozu
Für eine Person (Lars), die ihre Jobsuche lokal und nachvollziehbar führen will:
Stellen aus öffentlichen Quellen sammeln, gegen ein eigenes Profil bewerten, Bewerbungen
mit Wiedervorlagen verfolgen und Anschreiben/Lebenslauf aus geprüften Profil-Fakten
ableiten. Agent-nativ (Hermes-Tools), zusätzlich als Tab im Hermes-Dashboard und als CLI.

## Version 1 (≈ 5 Kernfunktionen)
| Nr | Funktion | Datenquelle / Schnittstelle | Abnahmetest |
|---|---|---|---|
| 1 | Quellen scannen und Stellen speichern (dedupliziert über Quellen) | Greenhouse `boards-api.greenhouse.io/v1/boards/<token>/jobs?content=true`, Ashby `api.ashbyhq.com/posting-api/job-board/<org>`, Lever `api.lever.co/v0/postings/<company>?mode=json`, BA `rest.arbeitsagentur.de/.../pc/v6/jobs` (opt-in) | `scan` legt Stellen an, zweiter Lauf legt keine Dubletten an |
| 2 | Profil als kanonische Markdown-Datei lesen und schreiben | `profile.md` im Datenordner | `profile` zeigt geparste Fakten; `profile --init` legt Vorlage an |
| 3 | Bewertung 1–5 mit Gründen und Lücken | deterministische Regeln in `scoring.py`, optional Agent-Bewertung (`scorer=agent`) | Test: starker Treffer ≥ 4.0 `apply`, Ausschlussbegriff 1.0 `skip` |
| 4 | Bewerbungs-Tracker mit Status und Follow-up | SQLite `state.db` (abgeleiteter Index) | `track --status applied` setzt Follow-up; `followups` listet fällige |
| 5 | Anschreiben und Lebenslauf als Entwurf (MD/HTML/PDF) | nur Fakten aus `profile.md` | `document` erzeugt 6 Dateien; PDF ist gültiges `%PDF`; keine erfundenen Angaben |

## Macht v1 ausdrücklich nicht
- Kein LinkedIn/Indeed/StepStone-Scraping, kein automatisches Absenden von Bewerbungen.
- Kein Modell-Call im Scoring (Agent kann Bewertung ersetzen).
- Keine Mehrbenutzer-/Server-Betrieb, keine Cloud, kein Sync.
- Keine PDF-Layouts mit Tabellen/Grafiken (nur Text-PDF plus HTML).

## Später
- Weitere Portale über JSON-Portal-Definitionen (Dossier-Idee), z. B. Interamt, Jobware.
- Erinnerungen per Notification/Cron (`job_search_status` liefert fällige Follow-ups).
- Lebenslauf-Varianten je Rolle, Anhänge an Bewerbungen.
- Import/Export des Trackers (Markdown-CSV).

## Grenzen (Datenlizenz, Limits, Plattformen, Kosten)
- BA-Endpunkt ist inoffiziell (kein offizieller API; AGB schließen Automatisierung aus) →
  opt-in, jederzeit brechbar. Greenhouse/Ashby/Lever sind öffentliche Board-APIs ohne Key.
- Kein SLA bei den Quellen; Scan bricht pro Quelle bei Fehler ab und berichtet ihn.
- Lizenz des eigenen Codes: Vorschlag MIT. Dossier ist AGPL-3.0 (kein Code übernommen),
  career-ops ist MIT (Ideen/Prinzipien).
- Kosten: keine (lokal, keine Modell-Aufrufe im Kern).

## Entscheidungen (Abnahme 1, Lars 2026-12-20)
1. Repo/Lizenz: **entschieden** — `n52853497/hermes-job-search`, public, **MIT** bestätigt (LICENSE liegt bei).
2. Tool-Sprache: **entschieden** — englische Tool-Namen (`job_search_*`), deutscher Text in Antworten/Feedback.
3. BA-Quelle in v1: **entschieden** — opt-in wie gebaut (Adapter vorhanden, Standard aus, in `config.json` aktivierbar).
4. PDF-Ausgabe: **entschieden** — eigener Text-PDF-Writer + HTML (keine Fremdbibliothek), zusätzlich Markdown.
5. Dokumentensprache: **entschieden (Lars, 2026-12-20)** — wählbar `de`/`en`; Default `de` in `config.json` (`documents.language`), pro Aufruf überschreibbar (`job_search_document language=…`, `hermes-job-search document <id> --lang en`). Weitere Sprachen (z. B. `fr`) über denselben Label-Block in `documents.py` ergänzbar.

## Versand (geprüft, nicht in v1)

Frage Lars: „wäre nach Abnahme sogar ein automatischer Versand möglich — natürlich erst nach Approval durch den Benutzer?“
Antwort: **ja, technisch möglich, aber bewusst nicht Teil von v1**. Machbar ist ein Versand über das eigene SMTP-Postfach (stdlib `smtplib` + `email`, Zugangsdaten nur aus lokaler, git-ignorierter Datei / Passwort-Manager, nie im Repo). Ein Portal-Formularversand (StepStone, LinkedIn & Co.) ist nicht robust automatisierbar — Scraping/Login-Bots sind gegen AGB und brechen ständig; dafür gibt es v1 nicht.
Design-Regeln, falls v2 das baut:
- Ein Versand ist **nie** automatisch im Scan/Dokumenten-Schritt; er braucht einen eigenen Aufruf mit expliziter Bestätigung pro Bewerbung (Draft → Lars sieht Empfänger, Betreff, Text und Anhänge → bestätigt → Versand; doppelte Bestätigung nötig, kein „alle senden“).
- Anhänge sind die generierten PDFs aus `documents/<firma>-<titel>-<id>/<lang>/`.
- Nach dem Versand wird der Tracker-Status auf `applied` gesetzt (mit Notiz „gesendet per SMTP an …“), Follow-up wie üblich.
- Fehlt die Bestätigung oder die SMTP-Konfiguration, bleibt nur der Entwurf; keine stillen Sends, kein Retry ohne Ansage.
Entscheidung für v2: **a) SMTP-Versand mit Bestätigungs-Gate — entschieden (Lars, 2026-12-20)**. Umsetzung erst nach Spec-Abnahme und nur mit expliziter Lars-Freigabe der SMTP-Zugangsdaten (nie im Chat, nie im Repo; Zugangsdaten in lokaler Datei außerhalb des Repos, z. B. `~/.hermes/job-search/smtp.json`, Rechte 600).
