# Recipe: Encrypted TCP Service Forwarding

- **Recipe ID:** `tcp.encrypted-forward`
- **Recipe version:** `1.0.0`
- **User goal:** `service.forward.tcp`
- **Status:** First recipe implementation; static input/graph/pair checks are implemented. Exact installed-Core acceptance and live traffic are not yet tested.

## User experience

The user describes one result: make a TCP service reachable through another WaterWall server. The first recipe asks for five fields only:

1. Local port on the source machine.
2. Public address of the destination WaterWall server.
3. TCP port exposed by that WaterWall server.
4. Address of the final service as seen from the destination server.
5. Port of that final service.

The local listener binds to `127.0.0.1` by default, so the forwarded service is not exposed on every source-machine interface. The destination-side WaterWall listener binds to `0.0.0.0` so remote clients can reach it. A later UX revision may provide a carefully explained advanced bind-address option; it must not be added as arbitrary node editing.

## Fixed topology

Client:

`TcpListener -> EncryptionClient -> TcpConnector`

Server:

`TcpListener -> EncryptionServer -> TcpConnector`

The Client connector address/port is the destination server address and its WaterWall listener port. The Server connector address/port is the final service. Both encryption peers receive byte-for-byte identical `algorithm`, `password`, `salt`, `kdf-iterations`, and `max-frame-size` settings.

The registry is a static allowlist. User input cannot select a Python module, Node type, import path, graph fragment, shell command, or arbitrary WaterWall setting.

## Cryptographic inputs

The generator creates a fresh password from 24 cryptographically random bytes, encoded as 32 URL-safe ASCII characters. This fits the current Layer-4 Core limit of 32 UTF-8 bytes when KDF iterations are greater than one. It generates a separate 16-byte random salt encoded as 32 hexadecimal characters. No secret is accepted from ordinary user input in this first version.

The recipe uses `chacha20-poly1305`, `kdf-iterations: 20000`, and `max-frame-size: 16356`, matching the official two-server tutorial's documented settings and current node reference limits.

The generated JSON files contain the shared password. Treat both files as secrets: do not log their contents, commit them, or send them through an untrusted channel. The module includes a redaction helper for logs/previews.

## User-facing limitations and warnings

- This is WaterWall's AEAD record encryption, **not TLS**. It does not create a TLS certificate handshake or make the connection look like HTTPS.
- The Core documentation states that TCP stream mode does not independently detect replay of a previously valid record.
- The destination server port must already be reachable through the host/provider network policy. This recipe does not change firewall, NAT, routes, sysctl, interfaces, or forwarding.
- The final destination service must be reachable from the destination WaterWall process.
- A valid generated pair does not prove that the installed binary contains these node types, accepts these exact files, starts, completes a handshake, or carries application traffic.

## Validation and evidence boundaries

Implemented in this slice:

1. Input validation for hostnames/IP literals and integer TCP ports.
2. Recipe contract validation, including rejection of unknown fields.
3. Fixed graph-shape validation for the exact generated Client and Server chains.
4. Pair validation: shared encryption settings and matching transport/listener ports.
5. Secret-length check and log/preview redaction helper.

Not implemented or not proven yet:

- Extracted JSON Schema validation inside Manager 2.
- Exact installed-Core capability inspection.
- Running the exact target Core binary with both generated configs.
- Service startup, protocol handshake, real application payload, health, rollback, or performance.
- API, browser Wizard, download flow, or deployment.

## Source provenance reviewed for version 1.0.0

The following immutable upstream commits were checked for this recipe:

- WaterWall Core: `14113ad791bd6b8a0589b7df63029e9b7bf0bcc2` — source reports project version `1.6.4`. Its build file defines `TcpListener`, `TcpConnector`, `EncryptionClient`, and `EncryptionServer` as enabled by default, while allowing each to be disabled for a custom build. The exact installed build therefore still needs capability verification.
- WaterWall documentation: `719f346e7f0a695ff6e9236fe20bd5d5a3216ea6` — `Part 3: Config Files and Chains`, `EncryptionClient`, and `EncryptionServer` references.
- Manager 1 reference branch was inspected at `3339ff11d4ad1bfef4813fe58fbad5842063eff0`, particularly `backend/waterwall_manager/topology_builder.py`, `config_compiler.py`, `pair_validator.py`, and `backend/tests/test_topology_builder.py`. Manager 1 is an engineering reference, not a Manager 2 runtime dependency.

Useful upstream pages:

- https://radkesvat.github.io/WaterWall-Docs/docs/getting-started/tutorial-part3
- https://radkesvat.github.io/WaterWall-Docs/docs/noderefs/EncryptionClient
- https://radkesvat.github.io/WaterWall-Docs/docs/noderefs/EncryptionServer
- https://radkesvat.github.io/WaterWall-Docs/docs/noderefs/TcpListener
- https://radkesvat.github.io/WaterWall-Docs/docs/noderefs/TcpConnector

## Runtime permissions

The current recipe uses ordinary TCP listener/connector nodes and listener ports 1024 or higher, so its Core service does not need root. WaterWall does not require root for every possible chain: binding below port 1024 may require root or `CAP_NET_BIND_SERVICE`, while packet-level nodes such as `TunDevice` can require additional privileges. Any future recipe must declare and test its own privilege requirements; do not grant them to every Core process by default.

## Local test command

From the repository root:

```bash
PYTHONPATH=backend python -m unittest discover -s backend/tests -v
```
