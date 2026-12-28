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
"""Unit tests for storage_config mount source existence checks."""

import importlib
import pathlib
import sys

import pytest

pytestmark = pytest.mark.unit

ROOT = pathlib.Path(__file__).resolve().parents[3]
MODULE_UTILS = ROOT / "src" / "orchestrator" / "plugins" / "module_utils"
sys.path.insert(0, str(MODULE_UTILS))

validator = importlib.import_module(
    "orchestrator_validation.validators.storage_config_validator"
)


def _errors(mounts):
    errors = []
    validator._validate_mount_sources({"mounts": mounts}, errors, None)
    return errors


def test_oim_nfs_export_missing(tmp_path):
    missing = tmp_path / "slurm_scratch"
    errors = _errors([{"name": "scratch", "source": f"127.0.0.1:{missing}"}])
    assert len(errors) == 1
    assert "scratch" in errors[0] and str(missing) in errors[0]


def test_oim_nfs_export_present(tmp_path):
    assert _errors([{"name": "ok", "source": f"127.0.0.1:{tmp_path}"}]) == []


def test_remote_nfs_server_is_not_checked():
    assert _errors([{"name": "remote", "source": "192.0.2.10:/does/not/exist"}]) == []


def test_bind_source_under_oim_mount_missing(tmp_path):
    mounts = [
        {"name": "share", "source": "192.0.2.10:/x", "mount_point": str(tmp_path), "mount_on_oim": True},
        {"name": "iso", "source": f"{tmp_path}/node_scratch", "mount_point": "/mounted/scratch"},
    ]
    errors = _errors(mounts)
    assert len(errors) == 1 and "node_scratch" in errors[0]


def test_bind_source_under_oim_mount_present(tmp_path):
    (tmp_path / "node_scratch").mkdir()
    mounts = [
        {"name": "share", "source": "192.0.2.10:/x", "mount_point": str(tmp_path), "mount_on_oim": True},
        {"name": "iso", "source": f"{tmp_path}/node_scratch", "mount_point": "/mounted/scratch"},
    ]
    assert _errors(mounts) == []


@pytest.mark.parametrize(
    "source",
    ["/dev/sdc", "UUID=1234-abcd", "LABEL=data", "//server/share", "powervault:powervault2", "/mnt/node-local"],
)
def test_unverifiable_sources_are_skipped(source):
    assert _errors([{"name": "other", "source": source, "mount_point": "/mnt/x"}]) == []
