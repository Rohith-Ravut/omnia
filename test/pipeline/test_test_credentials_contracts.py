# Copyright 2026 Dell Inc. or its subsidiaries. All Rights Reserved.
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""Contracts of the test credentials the pipeline takes from OpenBao (``test_<domain>``).

A secret with exactly one string field holds the text of a whole file in it (orchestrator and
telemetry). The build_stream secret holds named fields instead, so a single ``gitlab_verify_token``
must become the mapping ``gitlab_verify_token: "..."`` and never the bare token.
"""

import json

import pytest

import pipeline_ci as ci

pytestmark = pytest.mark.unit

TOKEN = "glpat-secret-value-0123456789"


@pytest.fixture(name="bao")
def fixture_bao(monkeypatch):
    """Serve the fields of one OpenBao secret and record every message of the pipeline."""
    for name, value in {"BAO_SERVER_URL": "https://bao.test", "BAO_AUTH_ROLE": "role",
                        "VAULT_ID_TOKEN": "jwt", "BAO_DATA_PATH": "secret/data/automation"}.items():
        monkeypatch.setenv(name, value)
    state = {"fields": {}, "said": []}

    def fake_call(url, payload=None, token=None):
        if url.endswith("/login"):
            return {"auth": {"client_token": "t"}}
        return {"data": {"data": dict(state["fields"]), "metadata": {"version": 1}}}

    monkeypatch.setattr(ci, "_bao_call", fake_call)
    monkeypatch.setattr(ci, "_say", state["said"].append)
    return state


def test_a_single_field_secret_keeps_its_whole_file_meaning_for_other_domains(bao):
    """GIVEN one string field THEN bao_secret returns that string (orchestrator, telemetry)."""
    bao["fields"] = {"credentials": "provision_password: x\n"}
    assert json.loads(ci.bao_secret("test_orchestrator")) == "provision_password: x\n"


def test_fields_are_returned_without_the_metadata(bao):
    """GIVEN a KV v2 reply THEN only the secret's own fields are returned."""
    bao["fields"] = {"gitlab_verify_token": TOKEN}
    assert ci.bao_fields("test_build_stream") == {"gitlab_verify_token": TOKEN}


def test_render_mapping_writes_one_named_line_per_field():
    """GIVEN named fields THEN the text is a YAML mapping, never a bare value."""
    text = ci.render_mapping({"gitlab_verify_token": TOKEN})
    assert text == f'gitlab_verify_token: "{TOKEN}"\n'


@pytest.mark.parametrize("fields,fragment", [
    ({"gitlab_verify_token": TOKEN}, ""),
    ({"gitlab_verify_token": TOKEN, "oim_password": "a b c"}, ""),
    ({"gitlab_verify_token": TOKEN, "extra": "x"}, "unknown field(s) extra"),
    ({"gitlab_verify_token": ""}, "gitlab_verify_token must be a non-empty single-line string"),
    ({"gitlab_verify_token": "abc\ndef"}, "gitlab_verify_token must be a non-empty single-line"),
    ({"oim_password": 5}, "oim_password must be a non-empty single-line"),
])
def test_secret_fields_are_validated_by_name(fields, fragment):
    """GIVEN a build_stream secret THEN problems are reported by field name, never by value."""
    problem = ci.secret_fields_problem("build_stream", fields)
    assert (fragment in problem) if fragment else problem == ""
    assert TOKEN not in problem


def _stage(monkeypatch, tmp_path):
    placed = []

    class Layout:  # pylint: disable=too-few-public-methods
        """Stub of the project layout: no test_config files in the project."""

        def __init__(self, _cluster):
            pass

        def test_dir(self, _domain):
            return str(tmp_path)

    monkeypatch.setattr(ci, "Layout", Layout)
    monkeypatch.setattr(ci, "_dry_run", lambda _what: False)
    monkeypatch.setattr(ci, "install_path", lambda: "/pipeline")
    monkeypatch.setattr(ci, "_put", lambda path, data, mode="600": placed.append((path, data)) or 0)
    monkeypatch.setattr(ci, "_run", lambda *_a, **_k: 0)
    monkeypatch.delenv("AUTOMATION_CLUSTER_TEST_CREDS", raising=False)
    return placed


def test_a_single_gitlab_verify_token_field_is_staged_as_a_mapping(bao, monkeypatch, tmp_path):
    """GIVEN the secret test_build_stream with only gitlab_verify_token THEN test_creds.yml is a mapping."""
    bao["fields"] = {"gitlab_verify_token": TOKEN}
    placed = _stage(monkeypatch, tmp_path)
    assert ci._stage_test_files("automation_cluster", "build_stream", bao=True) == 0
    creds = [data for path, data in placed if path.endswith("/test_creds.yml")]
    assert creds == [f'gitlab_verify_token: "{TOKEN}"\n'.encode()]


def test_an_invalid_build_stream_secret_stops_the_job_without_the_value(bao, monkeypatch, tmp_path):
    """GIVEN an unknown field THEN the stage fails early and names only the field."""
    bao["fields"] = {"gitlab_verify_token": TOKEN, "surprise": "x"}
    placed = _stage(monkeypatch, tmp_path)
    assert ci._stage_test_files("automation_cluster", "build_stream", bao=True) == 1
    assert not [path for path, _ in placed if path.endswith("/test_creds.yml")]
    assert any("surprise" in line for line in bao["said"])
    assert not any(TOKEN in line for line in bao["said"])


def test_a_missing_secret_keeps_the_existing_credentials(bao, monkeypatch, tmp_path):
    """GIVEN no secret THEN a warning is printed and nothing is written."""
    bao["fields"] = {}
    placed = _stage(monkeypatch, tmp_path)
    assert ci._stage_test_files("automation_cluster", "build_stream", bao=True) == 0
    assert not [path for path, _ in placed if path.endswith("/test_creds.yml")]
    assert any("no test_build_stream credentials" in line for line in bao["said"])


def test_the_auth_hash_step_installs_the_suite_requirements_before_it_hashes(monkeypatch):
    """GIVEN a fresh Omnia venv THEN argon2-cffi (a test requirement) is installed before hash-auth."""
    monkeypatch.setattr(ci, "install_path", lambda: "/pipeline")
    script = ci._hash_build_stream_auth("/data/creds.yml", "/data/.key")
    assert script.index("pip install -q -r requirements.txt") < script.index("hash-auth")
    assert script.index("cd /pipeline/test/build_stream") < script.index("pip install")
    assert "library/domain_credentials.py hash-auth" in script
    assert "chown 10001:10001" in script
