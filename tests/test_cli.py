from __future__ import annotations

import json

from hermes_job_search.cli import main


def test_profile_init_then_read(profile_home, capsys):
    assert main(["profile"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["name"] == "Lars Beispiel"
    assert data["roles"] == ["data engineer", "platform engineer"]


def test_profile_init_in_empty_home(home, capsys):
    assert main(["profile"]) == 1
    assert main(["profile", "--init"]) == 0
    assert "created" in capsys.readouterr().out
    assert main(["profile", "--init"]) == 1


def test_status_and_list_output(profile_home, capsys):
    assert main(["status"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["jobs"] == 0 and data["profile"].endswith("profile.md")


def test_scan_without_profile_fails_cleanly(home, capsys):
    assert main(["scan"]) == 1
    assert "kein Profil" in capsys.readouterr().out


def test_followups_empty(profile_home, capsys):
    assert main(["followups"]) == 0
    assert json.loads(capsys.readouterr().out) == []


def test_profile_from_cv_writes_profile(profile_home, tmp_path, capsys):
    from hermes_job_search.cli import main

    cv = tmp_path / "cv.txt"
    cv.write_text("Lars Beispiel\nBerufserfahrung\nSenior Data Engineer — Beispiel GmbH   2021 – 2024\n"
                  "- Pipelines gebaut\nKenntnisse\nPython, SQL\n", encoding="utf-8")
    code = main(["profile", "--from-cv", str(cv)])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["ok"] is True
    assert out["parsed"]["name"] == "Lars Beispiel"
    assert out["backup"]
    assert (profile_home / "cv" / "cv.txt").exists()
