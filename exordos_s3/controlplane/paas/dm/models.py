#    Copyright 2025 Genesis Corporation.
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

import typing as tp

from gcl_sdk.agents.universal.dm import models as ua_models
from gcl_sdk.infra import constants as pc
from gcl_sdk.infra.dm import models as sdk_models
from restalchemy.dm import filters as ra_filters
from restalchemy.dm import models as ra_models
from restalchemy.dm import properties
from restalchemy.dm import types as ra_types

from exordos_s3.controlplane.dm import models


class S3InstanceNode(
    ra_models.ModelWithUUID,
    ua_models.TargetResourceKindAwareMixin,
):
    status = properties.property(
        ra_types.Enum([s.value for s in pc.InstanceStatus]),
        default=pc.InstanceStatus.NEW.value,
    )
    name = properties.property(ra_types.String(min_length=1, max_length=64))
    buckets = properties.property(ra_types.Dict())
    users = properties.property(ra_types.Dict())
    policies = properties.property(ra_types.Dict())
    access_keys = properties.property(ra_types.Dict())
    replication = properties.property(ra_types.Dict(), default=dict)
    replication_credentials = properties.property(ra_types.Dict(), default=dict)
    # Nodes of a distributed instance share one IAM and bucket state, and
    # only one of them applies the target to it.
    reconciler = properties.property(ra_types.Boolean(), default=True)
    # Reported by the node, never sent to it: whether its RustFS serves
    # requests. Not a target field, so it only changes the full hash.
    ready = properties.property(ra_types.Boolean(), default=False)
    tls_cert_pem = properties.property(ra_types.String(max_length=8192), default="")

    @classmethod
    def get_resource_kind(cls) -> str:
        """Return the resource kind."""
        return "s3_instance_node"

    def to_ua_resource(self, *args, **kwargs):
        resource = super().to_ua_resource(*args, **kwargs)
        if self.replication_credentials:
            # Credentials travel to the agent, while their revision participates
            # in the target hash and their values stay out of actual reports.
            resource.value = {
                **resource.value,
                "replication_credentials": self.replication_credentials,
            }
        return resource

    def get_resource_target_fields(self) -> tp.Collection[str]:
        """Return the collection of target fields.

        Refer to the Resource model for more details about target fields.
        """
        fields = {
            "uuid",
            "name",
            "buckets",
            "users",
            "policies",
            "access_keys",
        }
        if self.replication:
            fields.add("replication")
        # Only the other nodes of a distributed instance carry the flag, so
        # single node targets keep their hash and agents built before the
        # field existed never receive it.
        if not self.reconciler:
            fields.add("reconciler")
        return frozenset(fields)


class S3Instance(
    models.S3Instance,
    ua_models.InstanceWithDerivativesMixin,
):
    __master_model__ = sdk_models.NodeSet
    __derivative_model_map__: tp.ClassVar[dict[str, type]] = {
        "s3_instance_node": S3InstanceNode,
    }

    @classmethod
    def get_resource_kind(cls) -> str:
        """Return the resource kind."""
        return "s3_instance"

    def get_resource_target_fields(self) -> tp.Collection[str]:
        """Return the collection of target fields.

        Refer to the Resource model for more details about target fields.
        """
        return frozenset(
            (
                "uuid",
                "name",
            )
        )

    def get_actual_nodeset(self):
        res = ua_models.Resource.objects.get_one(
            filters={
                "uuid": ra_filters.EQ(self.uuid),
                "kind": ra_filters.EQ("node_set"),
            }
        )
        return self.__master_model__.from_ua_resource(res)
