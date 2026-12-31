#    Copyright 2026 Genesis Corporation.
#
#    All Rights Reserved.
#
#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.

import configparser
import os
import pathlib
import shlex
import subprocess

REPOSITORY_ROOT = pathlib.Path(__file__).resolve().parents[3]
RUSTFS_DATA_PATH = "/var/lib/rustfs/data"


def _unit(name: str) -> configparser.ConfigParser:
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    parser.optionxform = str
    parser.read(REPOSITORY_ROOT / "etc/systemd" / name)
    return parser


def test_image_install_enables_but_does_not_start_dataplane_agent() -> None:
    commands = [
        shlex.split(line.removeprefix("sudo "))
        for line in (REPOSITORY_ROOT / "exordos/images/dp_install.sh")
        .read_text()
        .splitlines()
        if line.startswith("sudo systemctl")
    ]
    agent_commands = [
        command for command in commands if "exordos-metapaas-s3-agent" in command
    ]

    assert agent_commands == [["systemctl", "enable", "exordos-metapaas-s3-agent"]]


def test_rustfs_syncs_cluster_hosts_before_start() -> None:
    unit = _unit("exordos-metapaas-rustfs.service")
    install = (REPOSITORY_ROOT / "exordos/images/dp_install.sh").read_text()

    commands = (
        REPOSITORY_ROOT / "etc/systemd/exordos-metapaas-rustfs.service"
    ).read_text()
    assert "ExecStartPre=+/usr/local/bin/exordos-s3-sync-hosts" in commands.splitlines()
    assert unit["Service"]["ExecStartPre"] == "+/usr/local/bin/exordos-s3-ensure-tls"
    assert "/usr/local/bin/exordos-s3-ensure-tls" in install
    assert "/usr/local/bin/exordos-s3-sync-hosts" in install


def test_rustfs_stuck_at_start_can_be_killed() -> None:
    unit = _unit("exordos-metapaas-rustfs.service")

    assert unit["Service"].get("SendSIGKILL", "yes") != "no"


def test_tls_leaf_is_persistent_and_incomplete_pairs_fail(tmp_path: pathlib.Path):
    script = REPOSITORY_ROOT / "exordos/images/ensure_tls.sh"
    tls = tmp_path / "tls"
    env = {
        "PATH": os.environ["PATH"],
        "RUSTFS_TLS_PATH": str(tls),
        "EXORDOS_S3_TLS_NAME": "rustfs-11111111-1111-1111-1111-111111111111.internal",
    }
    subprocess.run(["bash", script], env=env, check=True, capture_output=True)
    leaf = (tls / "rustfs_cert.pem").read_bytes()
    key = tls / "rustfs_key.pem"
    assert key.stat().st_mode & 0o077 == 0
    subprocess.run(["bash", script], env=env, check=True, capture_output=True)
    assert (tls / "rustfs_cert.pem").read_bytes() == leaf
    key.unlink()
    assert subprocess.run(["bash", script], env=env, capture_output=True).returncode
    assert (tls / "rustfs_cert.pem").read_bytes() == leaf


def _sync_hosts(hosts_file: pathlib.Path, hosts: str | None) -> None:
    env = os.environ.copy()
    env["EXORDOS_S3_HOSTS_FILE"] = str(hosts_file)
    env.pop("EXORDOS_S3_HOSTS", None)
    if hosts is not None:
        env["EXORDOS_S3_HOSTS"] = hosts
    subprocess.run(
        ["bash", str(REPOSITORY_ROOT / "exordos/images/sync_hosts.sh")],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )


def test_sync_hosts_manages_its_block_only(tmp_path: pathlib.Path) -> None:
    hosts_file = tmp_path / "hosts"
    hosts_file.write_text("127.0.0.1 localhost\n127.0.1.1 self\n")

    _sync_hosts(hosts_file, "10.0.0.1=node1.x,10.0.0.2=node2.x")
    _sync_hosts(hosts_file, "10.0.0.9=node1.x,10.0.0.2=node2.x")

    assert hosts_file.read_text() == (
        "127.0.0.1 localhost\n"
        "127.0.1.1 self\n"
        "# BEGIN exordos-s3 cluster\n"
        "10.0.0.9 node1.x\n"
        "10.0.0.2 node2.x\n"
        "# END exordos-s3 cluster\n"
    )

    _sync_hosts(hosts_file, None)

    assert hosts_file.read_text() == "127.0.0.1 localhost\n127.0.1.1 self\n"


def test_dataplane_agent_waits_for_bootstrap() -> None:
    unit = _unit("exordos-metapaas-s3-agent.service")

    assert "exordos-bootstrap.service" in unit["Unit"]["Wants"].split()
    assert "exordos-bootstrap.service" in unit["Unit"]["After"].split()


def test_rustfs_requires_the_persistent_data_mount() -> None:
    unit = _unit("exordos-metapaas-rustfs.service")

    assert unit["Unit"]["RequiresMountsFor"] == RUSTFS_DATA_PATH
    assert unit["Unit"]["AssertPathIsMountPoint"] == RUSTFS_DATA_PATH


def test_bootstrap_starts_rustfs_after_persistent_data_migration(
    tmp_path: pathlib.Path,
) -> None:
    call_log = tmp_path / "calls.log"
    bootstrap_lib = tmp_path / "lib_bootstrap.sh"
    bootstrap_lib.write_text(
        """
record() { printf '%s\\n' "$*" >> "$CALL_LOG"; }
find_persistent_disk() { record find_persistent_disk; printf '/dev/test-disk\\n'; }
prepare_persistent_disk() { record prepare_persistent_disk "$@"; }
migrate_to_persistent_restart() { record migrate_to_persistent_restart "$@"; }
migrate_to_persistent_stop_start() { record migrate_to_persistent_stop_start "$@"; }
persist_migrate_complete() { record persist_migrate_complete; }
""".strip()
        + "\n"
    )

    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    sudo = fake_bin / "sudo"
    sudo.write_text('#!/usr/bin/env bash\nprintf \'sudo %s\\n\' "$*" >> "$CALL_LOG"\n')
    sudo.chmod(0o755)

    env = os.environ.copy()
    env.update(
        {
            "CALL_LOG": str(call_log),
            "EXORDOS_BOOTSTRAP_LIB": str(bootstrap_lib),
            "PATH": f"{fake_bin}:{env['PATH']}",
            "PERSISTENT_MOUNT": "/mnt/persistent",
        }
    )
    subprocess.run(
        ["bash", str(REPOSITORY_ROOT / "exordos/images/dp_bootstrap.sh")],
        check=True,
        env=env,
        capture_output=True,
        text=True,
    )

    assert call_log.read_text().splitlines() == [
        "find_persistent_disk",
        "prepare_persistent_disk /dev/test-disk /mnt/persistent xfs",
        (
            "migrate_to_persistent_restart /var/log "
            "/mnt/persistent/var/log systemd-journald rsyslog"
        ),
        (
            "migrate_to_persistent_stop_start /var/lib/rustfs/data "
            "/mnt/persistent/var/lib/rustfs/data exordos-metapaas-rustfs"
        ),
        "persist_migrate_complete",
        "sudo systemctl enable --now exordos-metapaas-rustfs",
    ]
