# Checkliste hermes-job-search

Nova hakt ab. Stand gilt aus dieser Datei, nicht aus dem Chat.

## Stufen
- [ ] 0 Vorprüfung `docs/vorpruefung.md` — Lars gelesen
- [x] 1 Gerüst committet (`git ls-files` geprüft) — e09a376
- [x] 2 Spec — **Abnahme 1** (2026-12-20, alle 5 Fragen entschieden, Status in `SPEC.md`)
- [ ] 2b Gestaltung — **Abnahme 2** (nur mit Oberfläche)
- [ ] 3 Aufträge v1 (Liste unten)
- [ ] 4 Prüfung bestanden, gemergt
- [ ] 5 Release-Kandidat, Handtest Lars, ein Fix-Durchgang
- [ ] 6 Veröffentlichung — **nur Lars**

## Aufträge
| Job | Lane | Karte | Status | Commit |
|---|---|---|---|---|
| v1 Kern (Quellen, Score, Tracker, Dokumente) | Umsetzung | – | Gerüst gebaut, Tests grün | s. `git log` |
| v1 Dashboard-Tab | Umsetzung | – | Gerüst gebaut | s. `git log` |

## Unbeaufsichtigter Lauf
- Reihenfolge: Spec-Abnahme → Feinschliff nach Abnahme-Befunden → Prüf-Lane → Merge nach Freigabe.
- Merge-Folge: eine Befehlskette, Abbruch bei Rot (`pytest -q`).
- Wartet auf Lars: Repo anlegen/pushen (public), Abnahme 1, GitHub Project, Lizenz bestätigen.
- Bericht um <Zeit>: Neu / Geprüft / Wissenswert / Aufgeräumt / Offen
