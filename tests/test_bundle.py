from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def manifest():
    return json.loads((ROOT / "dashboard" / "manifest.json").read_text(encoding="utf-8"))


def test_manifest_points_to_existing_relative_files():
    m = manifest()
    assert m["name"] == "hermes-job-search"
    assert m["tab"]["path"].startswith("/")
    entry = m["entry"]
    css = m["css"]
    api = m["api"]
    for rel in (entry, css, api):
        assert not rel.startswith("/") and ".." not in Path(rel).parts
        assert (ROOT / "dashboard" / rel).is_file(), rel


def test_bundle_registers_tab_component_and_uses_sdk_fetch():
    js = (ROOT / "dashboard" / "dist" / "index.js").read_text(encoding="utf-8")
    assert 'registry.register("hermes-job-search", JobSearchApp)' in js
    assert "window.__HERMES_PLUGIN_SDK__" in js
    assert "/api/plugins/hermes-job-search" in js
    assert "SDK.authedFetch" in js
    assert "fetch(" not in js.replace("authedFetch", "").replace("apiGet", "")  # only authedFetch


def test_bundle_is_valid_javascript():
    node = shutil.which("node")
    if not node:
        pytest.skip("node not installed")
    result = subprocess.run([node, "--check", str(ROOT / "dashboard" / "dist" / "index.js")],
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


def test_plugin_entrypoint_imports_register():
    init = (ROOT / "__init__.py").read_text(encoding="utf-8")
    assert "register" in init
    assert (ROOT / "hermes_job_search" / "plugin.py").is_file()
