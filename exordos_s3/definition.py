#    Copyright 2026 Genesis Corporation.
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

import os

from exordos_metapaas import registry

from exordos_s3.controlplane.api import routes


class S3Definition(registry.PaaSDefinition):
    """S3aaS as a metapaas plugin: control-plane API, dataplane (rustfs) and
    all the runtime wiring (builders, core-agent models, IAM perms) declared
    through the registry contract so the metapaas runtime hosts it generically.
    """

    slug = "s3"
    element_name = "s3aas"

    def get_type_route(self):
        return routes.S3Route

    def get_migrations_path(self):
        return os.path.join(os.path.dirname(__file__), "migrations")

    def get_builders(self, core_username, core_password, core_api_base_url, project_id):
        from exordos_s3.controlplane.infra.dm import models
        from exordos_s3.controlplane.infra.services import builder
        from exordos_s3.controlplane.paas.dm import models as dm_models
        from exordos_s3.controlplane.paas.services import builder as services_builder

        return [
            builder.CoreInfraBuilder(
                core_username=core_username,
                core_password=core_password,
                core_api_base_url=core_api_base_url,
                project_id=project_id,
                instance_model=models.S3Instance,
            ),
            services_builder.S3InstanceBuilder(instance_model=dm_models.S3Instance),
        ]

    def get_agent_models(self):
        # Keys are resource sub-paths under types.s3; the runtime prefixes them
        # with em_<element>_types_s3_ to match the element-manager target kind.
        return {
            "versions": "exordos_s3.controlplane.dm.models:S3Version",
            "instances": "exordos_s3.controlplane.infra.dm.models:S3Instance",
            "instances.buckets": "exordos_s3.controlplane.dm.models:S3Bucket",
            "instances.buckets.replication_targets": "exordos_s3.controlplane.dm.models:S3ReplicationTarget",
            "instances.buckets.replication_targets.rules": "exordos_s3.controlplane.dm.models:S3ReplicationRule",
            "instances.policies": "exordos_s3.controlplane.dm.models:S3Policy",
            "instances.users": "exordos_s3.controlplane.dm.models:S3User",
            "instances.users.access_keys": "exordos_s3.controlplane.dm.models:S3AccessKey",
            "instances.users.policies": "exordos_s3.controlplane.dm.models:S3UserPolicyAttachment",
        }

    def get_agent_filters(self):
        # versions are shared across the project (scoped by description carrying
        # the project id); everything else scopes by project_id.
        return {
            "versions": "description",
            "instances": "project_id",
            "instances.buckets": "project_id",
            "instances.buckets.replication_targets": "project_id",
            "instances.buckets.replication_targets.rules": "project_id",
            "instances.policies": "project_id",
            "instances.users": "project_id",
            "instances.users.access_keys": "project_id",
            "instances.users.policies": "project_id",
        }
