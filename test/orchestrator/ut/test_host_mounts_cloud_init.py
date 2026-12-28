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

"""Mounts of storage_config.yml that use ``groups:`` must reach the node.

mount_config resolves ``groups:`` (PXE GROUP_NAME values) into ``host_mount_map``.
The functional-group templates must write that map into the cloud-init runcmd of
the targeted hosts, otherwise the mount is validated but never applied.
"""

from __future__ import annotations

from pathlib import Path

import jinja2
import pytest
import yaml

pytestmark = pytest.mark.unit

TEMPLATE_DIR = (
    Path(__file__).resolve().parents[3]
    / "src/orchestrator/roles/provision_common/templates/metadata_svc"
)
GROUP_TEMPLATES = sorted(TEMPLATE_DIR.glob("ms-group-*.yaml.j2"))

HOST_MOUNT_MAP = {
    "slurm-node-1": {
        "mounts": [
            [
                "10.45.2.150:/mnt/nfs/slurm_scratch",
                "/mnt/slurm_scratch",
                "nfs",
                "nosuid,rw,sync,hard,intr",
                "0",
                "0",
            ]
        ],
        "runcmd": ["chmod 1777 /mnt/slurm_scratch"],
    },
    "login-node": {
        "mounts": [["/share_slurm/node_scratch", "/mounted/scratch", "auto", "defaults", "0", "0"]],
        "runcmd": ["mkdir -pv /mounted/scratch/$(cloud-init query local_hostname)"],
    },
}


def _render(hosts):
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATE_DIR)), trim_blocks=True)
    return env.get_template("configure_host_mounts.yaml.j2").render(
        host_mount_fg_hosts=hosts, host_mount_map=HOST_MOUNT_MAP
    )


def test_host_mounts_are_guarded_by_hostname():
    runcmd = yaml.safe_load("runcmd:\n" + _render(["slurm-node-1"]))["runcmd"]
    assert len(runcmd) == 1
    assert 'if [ "$(hostname -s)" = "slurm-node-1" ]; then' in runcmd[0]
    assert (
        'echo "10.45.2.150:/mnt/nfs/slurm_scratch /mnt/slurm_scratch nfs '
        'nosuid,rw,sync,hard,intr 0 0" >> /etc/fstab'
    ) in runcmd[0]
    assert runcmd[0].index("mkdir -pv /mnt/slurm_scratch") < runcmd[0].index("chmod 1777")
    assert "login-node" not in runcmd[0]


def test_hosts_without_entries_render_nothing():
    assert _render([]).strip() == ""
    assert _render(["slurm-node-2"]).strip() == ""


@pytest.mark.parametrize("template", GROUP_TEMPLATES, ids=lambda p: p.name)
def test_group_templates_do_not_drop_host_mounts(template):
    text = template.read_text()
    assert "host_mount_map block removed" not in text
    if "mount -av" in text and "client_mount_path" in text:
        assert "configure_host_mounts.yaml.j2" in text
