#    Copyright 2025-2026 Genesis Corporation.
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

import contextlib
import typing as tp
from unittest import mock
import uuid as sys_uuid

import pytest

from exordos_s3 import version_ref
from exordos_s3.controlplane.dm import models


def _instance(**kwargs: tp.Any) -> models.S3Instance:
    params = {
        "name": "s3",
        "project_id": sys_uuid.uuid4(),
        "cpu": 1,
        "ram": 1024,
        "disk_size": 10,
        "nodes_number": 1,
        "version": models.S3Version(name="rustfs", image="http://image"),
    }
    params.update(kwargs)
    return models.S3Instance(**params)


def _distributed(**kwargs: tp.Any) -> models.S3Instance:
    return _instance(
        kind=models.S3InstanceKind.DISTRIBUTED.value, **{"nodes_number": 4, **kwargs}
    )


class TestInstanceKind:
    def test_tls_is_opt_in_for_single_node(self) -> None:
        assert not _instance().tls_enabled
        _instance(tls_enabled=True)._validate_kind()
        with pytest.raises(models.S3ValidationError, match="TLS"):
            _distributed(tls_enabled=True)._validate_kind()

    def test_single_node_requires_one_node(self) -> None:
        with pytest.raises(models.S3ValidationError, match="nodes_number=1"):
            _instance(nodes_number=2)._validate_kind()

    def test_single_node_has_no_parity(self) -> None:
        with pytest.raises(models.S3ValidationError, match="parity"):
            _instance(parity=1)._validate_kind()

    @pytest.mark.parametrize("nodes_number", [4, 7, 16])
    def test_distributed_nodes_number(self, nodes_number: int) -> None:
        _distributed(nodes_number=nodes_number)._validate_kind()

    @pytest.mark.parametrize("nodes_number", [1, 3])
    def test_distributed_needs_four_nodes(self, nodes_number: int) -> None:
        with pytest.raises(models.S3ValidationError, match="between 4 and 16"):
            _distributed(nodes_number=nodes_number)._validate_kind()

    @pytest.mark.parametrize(
        ("nodes_number", "parity"), [(4, None), (4, 1), (4, 2), (7, 3)]
    )
    def test_distributed_parity(self, nodes_number: int, parity: int | None) -> None:
        _distributed(nodes_number=nodes_number, parity=parity)._validate_kind()

    @pytest.mark.parametrize(("nodes_number", "parity"), [(4, 3), (7, 4)])
    def test_parity_is_at_most_half_of_nodes(
        self, nodes_number: int, parity: int
    ) -> None:
        with pytest.raises(models.S3ValidationError, match="half"):
            _distributed(nodes_number=nodes_number, parity=parity)._validate_kind()


class TestInstanceUpdate:
    def test_tls_only_changes_in_one_direction(self) -> None:
        instance = _instance(tls_enabled=True)
        instance.tls_enabled = False
        with pytest.raises(models.S3ValidationError, match="TLS"):
            instance._validate_update()
        instance = _instance()
        instance.tls_enabled = True
        instance._validate_update()

    @pytest.mark.parametrize(
        ("field", "value"),
        [
            ("kind", models.S3InstanceKind.SINGLE_NODE.value),
            ("nodes_number", 5),
            ("parity", 2),
            ("cpu", 2),
            ("ram", 2048),
        ],
    )
    def test_distributed_layout_is_immutable(self, field: str, value: tp.Any) -> None:
        instance = _distributed(parity=1)
        setattr(instance, field, value)

        with pytest.raises(models.S3ValidationError, match=f"{field} can't be changed"):
            instance._validate_update()

    def test_distributed_disk_grows(self) -> None:
        instance = _distributed()
        instance.disk_size = 20
        instance.members = {"node": {"ordinal": 1, "ipv4": "10.0.0.1"}}

        instance._validate_update()

    def test_disk_does_not_shrink(self) -> None:
        instance = _distributed()
        instance.disk_size = 9

        with pytest.raises(models.S3ValidationError, match="shrink"):
            instance._validate_update()

    def test_single_node_resources_change(self) -> None:
        instance = _instance()
        instance.cpu = 2
        instance.ram = 2048

        instance._validate_update()


class TestInstanceVersionReference:
    @pytest.mark.parametrize("operation", ["insert", "update"])
    @pytest.mark.parametrize("force", [False, True])
    @pytest.mark.parametrize("invalid", ["malformed", "other-version", "other-image"])
    def test_rejects_untrusted_reference(self, operation, force, invalid):
        instance = _instance()
        if invalid == "malformed":
            ref = "not-a-version-reference"
        elif invalid == "other-version":
            ref = version_ref.build_version_ref(
                str(sys_uuid.uuid4()), instance.version.image
            )
        else:
            ref = version_ref.build_version_ref(
                str(instance.version.uuid), "http://untrusted"
            )
        instance.version_ref = ref
        with mock.patch.object(
            models.audit_sdk_models.AuditLogSQLStorableMixin, operation
        ) as persist:
            with pytest.raises(
                models.S3ValidationError, match="version_ref must match"
            ):
                getattr(instance, operation)(
                    **({"force": force} if operation == "update" else {})
                )
            persist.assert_not_called()

    @pytest.mark.parametrize("operation", ["insert", "update"])
    @pytest.mark.parametrize(
        "image", ["urn:images:trusted", "https://host:8443/image.raw"]
    )
    @pytest.mark.parametrize("empty", [False, True])
    def test_accepts_selected_version_or_legacy_fallback(self, operation, image, empty):
        instance = _instance(version_ref="old-ref" if operation == "update" else "")
        instance.version.image = image
        # Validate against the image, even if the stored version_ref is stale.
        instance.version.version_ref = "stale-ref"
        instance.version_ref = (
            ""
            if empty
            else version_ref.build_version_ref(str(instance.version.uuid), image)
        )
        with mock.patch.object(
            models.audit_sdk_models.AuditLogSQLStorableMixin, operation
        ) as persist:
            getattr(instance, operation)()
            persist.assert_called_once()

    def test_unrelated_update_after_version_image_changes(self):
        version = models.S3Version(name="rustfs", image="urn:images:old")
        instance = _instance(
            version=version,
            version_ref=version_ref.build_version_ref(str(version.uuid), version.image),
        )
        version.image = "urn:images:new"
        instance.status = models.S3Status.ACTIVE.value
        with mock.patch.object(
            models.audit_sdk_models.AuditLogSQLStorableMixin, "update"
        ) as persist:
            instance.update()
            persist.assert_called_once()


class TestBucketVersioning:
    @pytest.mark.parametrize("enabled", [False, True])
    @pytest.mark.parametrize("force", [False, True])
    def test_object_lock_requires_versioning(self, force, enabled):
        instance = _instance()
        bucket = models.S3Bucket(
            name="locked-bucket",
            instance=instance,
            project_id=instance.project_id,
            object_lock_enabled=True,
            versioning_enabled=True,
        )
        bucket.versioning_enabled = enabled
        engine = mock.Mock()
        engine.session_manager.return_value = contextlib.nullcontext(mock.Mock())
        with (
            mock.patch.object(models.S3Bucket, "_get_engine", return_value=engine),
            mock.patch.object(
                models.S3Bucket, "get_replication_targets", return_value=[]
            ),
            mock.patch.object(models.InstanceChildModel, "update") as update,
        ):
            if enabled:
                bucket.update(force=force)
                update.assert_called_once()
            else:
                with pytest.raises(models.S3ValidationError, match="object lock"):
                    bucket.update(force=force)
                update.assert_not_called()


class TestBucketNameType:
    @pytest.fixture
    def bucket_name(self) -> models.BucketNameType:
        return models.BucketNameType()

    @pytest.mark.parametrize(
        "name",
        [
            "abc",
            "my-bucket",
            "my.bucket.name",
            "bucket123",
            "1-2-3",
            "a" * 63,
            # AWS reserves these, RustFS does not, so they are accepted here.
            "xn--bucket",
            "sthree-bucket",
            "bucket-s3alias",
        ],
    )
    def test_valid_names(self, bucket_name: models.BucketNameType, name: str) -> None:
        assert bucket_name.validate(name) is True

    @pytest.mark.parametrize(
        "name",
        [
            "world_bucket",  # underscore
            "ab",  # too short
            "a" * 64,  # too long
            "MyBucket",  # uppercase
            "-bucket",  # leading hyphen
            "bucket-",  # trailing hyphen
            ".bucket",  # leading dot
            "bucket.",  # trailing dot
            "my..bucket",  # consecutive dots
            "my.-bucket",  # empty label
            "192.168.0.1",  # IPv4 address
            "bucket name",  # space
            "bucket\n",  # trailing newline
            None,
            123,
        ],
    )
    def test_invalid_names(
        self, bucket_name: models.BucketNameType, name: tp.Any
    ) -> None:
        assert bucket_name.validate(name) is False
