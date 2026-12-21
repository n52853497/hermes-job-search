from __future__ import annotations

import json
import stat

from hermes_job_search.config import (
    config_path,
    read_raw_config,
    set_source_credentials,
    source_credentials,
)
from tests.test_dashboard_api import load_plugin_api, make_client


def test_credentials_are_written_0600_and_status_never_leaks_values(profile_home):
    set_source_credentials(profile_home, "adzuna", {"app_id": "my-app-id", "app_key": "S3CRET-ADZUNA"})
    status = source_credentials(profile_home)
    assert status["adzuna"]["app_id"] is True and status["adzuna"]["app_key"] is True
    assert "S3CRET-ADZUNA" not in json.dumps(status)

    cfg_file = config_path(profile_home)
    assert stat.S_IMODE(cfg_file.stat().st_mode) == 0o600
    raw = read_raw_config(profile_home)
    assert raw["sources"]["adzuna"]["app_key"] == "S3CRET-ADZUNA"

    # empty string clears one field again
    set_source_credentials(profile_home, "adzuna", {"app_key": ""})
    assert source_credentials(profile_home)["adzuna"]["app_key"] is False
    assert read_raw_config(profile_home)["sources"]["adzuna"]["app_id"] == "my-app-id"


def test_credentials_api_sets_and_reports_without_echoing(profile_home):
    module = load_plugin_api()
    client = make_client(module)
    base = "/api/plugins/hermes-job-search"

    initial = client.get(f"{base}/sources/credentials").json()["sources"]
    assert initial["adzuna"]["app_key"] is False and initial["jsearch"]["api_key"] is False
    assert initial["jsearch"]["host"] == "openwebninja"

    res = client.post(f"{base}/sources/jsearch/keys",
                      json={"api_key": "JSECRET-123", "host": "rapidapi"})
    assert res.status_code == 200 and res.json()["set"]["api_key"] is True
    assert "JSECRET-123" not in res.text

    listing = client.get(f"{base}/sources/credentials")
    assert "JSECRET-123" not in listing.text
    assert listing.json()["sources"]["jsearch"] == {
        "enabled": False, "api_key": True, "host": "rapidapi",
    }

    assert client.post(f"{base}/sources/jsearch/keys", json={"host": "evil.example"}).status_code == 400
    assert client.post(f"{base}/sources/jsearch/keys", json={"app_id": "x"}).status_code == 400
    assert client.post(f"{base}/sources/freehire/keys", json={"api_key": "x"}).status_code == 400
