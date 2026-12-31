# Copyright 2026 Genesis Corporation.
# Licensed under the Apache License, Version 2.0.

from restalchemy.storage.sql import migrations


class MigrationStep(migrations.AbstarctMigrationStep):
    def __init__(self):
        self._depends = ["0003-version-ref.py"]

    @property
    def migration_id(self):
        return "8e0b80f4-a86f-4fc7-bb22-3dc69809c7cc"

    @property
    def is_manual(self):
        return False

    def upgrade(self, session):
        session.execute("""
            ALTER TABLE s3_instances
                ADD COLUMN tls_enabled BOOLEAN NOT NULL DEFAULT FALSE,
                ADD COLUMN tls_cert_pem VARCHAR(8192) NOT NULL DEFAULT ''
        """)

    def downgrade(self, session):
        session.execute("""
            DO $$
            BEGIN
                LOCK TABLE s3_instances IN ACCESS EXCLUSIVE MODE NOWAIT;
                IF EXISTS (SELECT 1 FROM s3_instances WHERE tls_enabled) THEN
                    RAISE EXCEPTION 'Cannot downgrade while TLS instances exist';
                END IF;
                ALTER TABLE s3_instances DROP COLUMN tls_enabled, DROP COLUMN tls_cert_pem;
            END $$
        """)


migration_step = MigrationStep()
