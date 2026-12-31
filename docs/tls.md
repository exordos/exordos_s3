# Single-node HTTPS

Set `tls_enabled` to `true` when creating or updating a `single_node` instance.
Upgrade the control plane and select the matching data plane image first.
Enabling TLS restarts RustFS on port 9000 and stops serving HTTP. Coordinate
the switch with all clients. Existing instances keep HTTP by default.
Distributed instances reject this option.

Wait for `ACTIVE` and a nonempty `tls_cert_pem` in the authenticated instance
response. Trust this public certificate for this instance only. Connect to
the instance address with the TLS server name `rustfs-<instance-uuid>.internal`
and verify the certificate and name. The name is a TLS identity and does not
require a public DNS record. Keep the original signed Host when proxying S3.
Never fall back to HTTP if the node is unready.

The node generates its key and a one-year self-signed certificate on the
persistent disk under `/persist/rustfs-tls`. A restart reuses the pair. For
planned renewal, stop RustFS, move the directory aside on the same disk
with root-only permissions, then start RustFS and refresh client trust from
the authenticated instance response. Verify a signed read before retiring
the previous pair. Restore the original directory on failure while the old
certificate remains valid. An incomplete pair stops startup.

The API rejects disabling TLS. An older image cannot safely serve an
instance with this setting. The schema downgrade refuses to drop the TLS
fields while any instance has TLS enabled.
