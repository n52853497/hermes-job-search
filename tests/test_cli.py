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
