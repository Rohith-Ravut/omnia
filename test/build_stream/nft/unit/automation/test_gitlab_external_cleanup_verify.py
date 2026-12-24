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

"""Unit tests of the external GitLab cleanup checks after the credential store was removed.

``build_stream.yml --tags cleanup`` removes build_stream_credentials.yml and its vault key, so the
checks cannot use the product ``gitlab_api_token``. They use the read-only ``gitlab_verify_token``
of the test credentials (``setup_env.sh --set-gitlab-verify-token``, OpenBao ``test_build_stream``)
and skip as unverified when it is not set.
"""

import sys
from unittest.mock import MagicMock

import pytest

try:
    import omnia_auto  # noqa: F401 # pylint: disable=unused-import
except ImportError:
    sys.modules["omnia_auto"] = MagicMock()
    sys.modules["omnia_auto.functions"] = MagicMock()
    sys.modules["omnia_auto.functions.process_security"] = MagicMock()
    sys.modules["omnia_auto.functions.runner_func"] = MagicMock()

# pylint: disable=wrong-import-position
from library.functions import gitlab_external_func as external
from library.functions import gitlab_mode_func as mode

pytestmark = pytest.mark.unit

TOKEN = "glpat-verify-secret-value"
GONE = {"success": False,
        "error": "Cannot decrypt /auto/omnia/build_stream/input/omnia_2300/"
                 "build_stream_credentials.yml (rc=1)"}
BLANK = {"success": False, "error": "gitlab_api_token is empty in build_stream_credentials.yml"}
VERIFYING = {"success": True, "error": "", "api": "https://gitlab.test/api/v4",
             "project_ref": "omnia%2Fomnia-catalog",
             "settings": {"namespace": "omnia", "project_path": "omnia/omnia-catalog"},
             "headers": {"PRIVATE-TOKEN": TOKEN}, "tls": object(), "project_id": ""}


def _patch(monkeypatch, product, creds=None, verifying=None):
    monkeypatch.setattr(external, "external_connection", lambda _host: product)
    monkeypatch.setattr(external, "load_test_credentials", lambda: creds or {})
    calls = []

    def fake_verifying(_host, token):
        calls.append(token)
        return verifying or VERIFYING

    monkeypatch.setattr(external, "external_verification_connection", fake_verifying)
    return calls


def test_product_credentials_are_used_when_they_still_exist(monkeypatch):
    """GIVEN a readable credential store THEN the verification token is not used."""
    product = dict(VERIFYING, headers={"PRIVATE-TOKEN": "product"})
    calls = _patch(monkeypatch, product, {"gitlab_verify_token": TOKEN})
    connection, result = external._cleanup_api_or_local(None, "external_cleanup_project_removed")
    assert connection is product and result is None and not calls


@pytest.mark.parametrize("product", [GONE, BLANK])
def test_verification_token_is_used_when_the_store_is_gone(monkeypatch, product):
    """GIVEN a removed or blanked store and a verification token THEN the checks use that token."""
    calls = _patch(monkeypatch, product, {"gitlab_verify_token": TOKEN})
    connection, result = external._cleanup_api_or_local(None, "external_cleanup_project_removed")
    assert result is None and connection["project_ref"] == "omnia%2Fomnia-catalog"
    assert calls == [TOKEN]


@pytest.mark.parametrize("product", [GONE, BLANK])
def test_check_is_skipped_as_unverified_without_a_verification_token(monkeypatch, product):
    """GIVEN a removed store and no verification token THEN the check is skipped, not failed."""
    calls = _patch(monkeypatch, product, {})
    connection, result = external._cleanup_api_or_local(None, "external_cleanup_project_removed")
    assert connection is None and result["skipped"] and not calls
    assert "gitlab_verify_token" in result["skip_reason"] and result["success"]


def test_other_connection_errors_still_fail(monkeypatch):
    """GIVEN an unrelated connection error THEN the check fails and no token is tried."""
    calls = _patch(monkeypatch, {"success": False, "error": "GitLab CA bundle /x is invalid"},
                   {"gitlab_verify_token": TOKEN})
    connection, result = external._cleanup_api_or_local(None, "external_cleanup_project_removed")
    assert connection is None and not result["success"] and not result.get("skipped")
    assert not calls


def test_failed_verification_connection_is_reported_without_the_token(monkeypatch):
    """GIVEN a verification token that cannot connect THEN the failure names it but hides the value."""
    _patch(monkeypatch, GONE, {"gitlab_verify_token": TOKEN},
           verifying={"success": False, "error": "GitLab CA bundle /x is invalid"})
    _, result = external._cleanup_api_or_local(None, "external_cleanup_project_removed")
    assert not result["success"]
    assert "gitlab_verify_token" in str(result["fields"]) and TOKEN not in str(result)


def test_unreadable_test_credentials_mean_no_verification_token(monkeypatch):
    """GIVEN test credentials that cannot be loaded THEN no verification token is assumed."""
    def broken():
        raise RuntimeError("module_root not configured")

    monkeypatch.setattr(external, "load_test_credentials", broken)
    assert external._verification_token() == ""


def test_verification_connection_uses_the_config_and_addresses_the_project_by_path(monkeypatch):
    """GIVEN only build_stream_config.yml THEN the connection needs no credential store."""
    config = {"gitlab_mode": "external", "gitlab_external_url": "https://gitlab.test/",
              "gitlab_project_namespace": "omnia", "gitlab_project_name": "omnia-catalog",
              "gitlab_ca_cert_path": "/etc/ca.pem"}
    resolved = {"success": True, "mode": "external", "config": config, "path": "/in/c.yml",
                "error": ""}
    monkeypatch.setattr(mode, "resolve_gitlab_mode", lambda _host: resolved)
    monkeypatch.setattr(mode, "domain_input_path", lambda _host, _domain: "/in")
    monkeypatch.setattr(mode, "external_tls", lambda _host, ca: ("tls", ca))
    monkeypatch.setattr(mode, "read_vault_mapping",
                        lambda *_a: pytest.fail("the credential store must not be read"))
    connection = mode.external_verification_connection(None, TOKEN)
    assert connection["success"] and connection["api"] == "https://gitlab.test/api/v4"
    assert connection["project_ref"] == "omnia%2Fomnia-catalog" and connection["project_id"] == ""
    assert connection["tls"] == ("tls", "/etc/ca.pem")
    assert connection["headers"] == {"PRIVATE-TOKEN": TOKEN}


def test_verification_connection_reports_a_bad_mode_without_a_token_in_the_message(monkeypatch):
    """GIVEN a hosted input file THEN the connection fails with the mode problem."""
    resolved = {"success": True, "mode": "hosted", "config": {}, "path": "/in/c.yml", "error": ""}
    monkeypatch.setattr(mode, "resolve_gitlab_mode", lambda _host: resolved)
    connection = mode.external_verification_connection(None, TOKEN)
    assert not connection["success"] and TOKEN not in connection["error"]
