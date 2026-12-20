# hermes-job-search

Local-first job search for one person, as a Hermes plugin (agent tools + dashboard
tab) and CLI. Inspired by career-ops and Dossier; original code.

## Wer schreibt wohin
| Lane | schreibt | liest |
|---|---|---|
| Planung | `SPEC.md`, `jobs/` | alles |
| Umsetzung | Quellcode, Tests, `CHANGELOG.md` | `SPEC.md`, eigener `jobs/…/BRIEF.md` |
| Prüfung | `QA-REPORT.md` (ändert keinen Code) | eingefrorener Stand |
| Doku | `README.md`, Release Notes | `SPEC.md`, Code |

## Feste Regeln
- Aufgabenquelle: dieses Repo (GitHub Project wird nach Freigabe von Lars verknüpft).
- Immer bei Lars: Öffentliches (Push auf öffentliche Repos, Tag, Release), Zugangsdaten,
  Schreiben in echte Daten, Kosten, jeder externe Schreibzugriff.
- Echte Daten liegen unter `~/.hermes/job-search` (`JOB_SEARCH_HOME`) und sind für Agenten
  nur lesbar; Tests nutzen `JOB_SEARCH_HOME=<scratch>`.
- Merge nur bei grünen Tests (Kette in `CHECKLIST.md`).
- Persönliches nur in `private/` (ignoriert).

## Stand
- Stufe 0: Vorprüfung `docs/vorpruefung.md` geschrieben, wartet auf Lars.
- Stufe 1: Gerüst steht (Code, Tests, Dashboard, `plugin.yaml`).
- Stufe 2: `SPEC.md` als Entwurf, **Abnahme 1 steht aus**.
