# Recipe: Encrypted TCP Service Forwarding

- **Recipe ID:** `tcp.encrypted-forward`
- **Recipe version:** `1.1.0`
- **User goal:** `service.forward.tcp`
- **Status:** Implemented with input, topology, pair, and canonical package validation. An isolated CI roundtrip has verified the pinned official Core v1.6.4 and byte-exact encrypted TCP application traffic. A deployment across two independent VPSs remains unverified.

## User experience

The user describes one result: make a TCP service reachable through another WaterWall server. Recipe 1.1.0 asks for seven endpoint values; it does not force a fixed port or bind address:

1. Client listener bind address on the source server.
2. Client listener port for incoming users/applications.
3. Public address of the destination WaterWall server.
4. Server WaterWall listener bind address on the destination server.
5. Server WaterWall listener/transport port.
6. Final service address as reached from the destination server.
7. Final service port.

Both listener addresses accept an explicit IP literal, including wildcard addresses such as `0.0.0.0` or `::`, loopback addresses, and specific local interface addresses. Both listener ports are user-selected and must be in the unprivileged range 1024-65535. The final service port is independently selected and may be any TCP port from 1-65535.

The Client listener may be exposed publicly when deliberately bound to a wildcard address; host and provider firewalls must then permit the intended users. The Server WaterWall listener bind address is also explicit, not hardcoded. A wildcard address in a listener is not interchangeable with a connector destination: `0.0.0.0` and `::` are bind addresses, while the final service address must identify a concrete reachable endpoint.

## Fixed topology

Client:

`TcpListener -> EncryptionClient -> TcpConnector`

Server:

`TcpListener -> EncryptionServer -> TcpConnector`

The Client listener uses the Client bind address/port. The Client connector address/port targets the destination server's WaterWall listener. The Server listener uses the independent Server bind address/port. The Server connector address/port targets the final service. Both encryption peers receive byte-for-byte identical `algorithm`, `password`, `salt`, `kdf-iterations`, and `max-frame-size` settings.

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

1. Input validation for connector hostnames/IP literals, explicit listener IP bind addresses, and integer TCP ports.
2. Recipe contract validation, including rejection of unknown fields.
3. Fixed graph-shape validation for the exact generated Client and Server chains.
4. Pair validation: shared encryption settings, matching transport/listener ports, and exact user-selected Client/Server bind addresses.
5. Secret-length check and log/preview redaction helper.
6. Canonical partner-package validation and regeneration; modified topology, unknown fields, and non-canonical configurations are rejected.
7. Local Core configuration application with atomic writes, permission-restricted files, rollback handling, and fixed Start/Stop/Restart controls.

### Current runtime evidence

The automated installer smoke test installs the official pinned WaterWall Core v1.6.4 and exercises the Manager 2 panel and its managed Core service. The live roundtrip test then:

- Applies the Server-side configuration through the panel API and starts the installed systemd Core service.
- Obtains the canonical Client partner package from that same panel API.
- Starts a second, independent official Core process using the partner configuration.
- Runs an encrypted TCP application-data roundtrip and verifies the returned payload byte-for-byte.
- Exercises Start, Restart, and Stop through the Manager 2 API.

Both managed Core execution and the independent client process run under the restricted `waterwall-manager2` service account in the isolated CI environment; the Core process is not run as root for this TCP recipe.

A backend API test also sends the first panel's actual Partner package through the successful `/api/core/import` endpoint using a separate runtime directory for the second panel. That API-level test uses a stubbed service controller; it does not substitute for two separately installed Manager 2 services.

### Not yet proven

- A complete deployment with two separate Manager 2 installations, each running its own systemd Core service, followed by a real Partner package export, transfer, import, and application traffic between those installations.
- Public-network/VPS reachability, provider firewalls, WAN routing, or long-duration operation.
- Performance, failover, resource limits under load, and production qualification.
- A generalized capability/privilege policy for future Recipes that may use privileged ports or packet-level nodes.

## Source provenance reviewed for version 1.0.0

The following immutable upstream commits were checked for this recipe:

- WaterWall Core: `14113ad791bd6b8a0589b7df63029e9b7bf0bcc2` — source reports project version `1.6.4`. Its build file defines `TcpListener`, `TcpConnector`, `EncryptionClient`, and `EncryptionServer` as enabled by default, while allowing each to be disabled for a custom build. Manager 2 pins the official v1.6.4 release and verifies its checksum and reported version; the isolated live roundtrip confirms that this pinned binary supports the nodes used by this Recipe. It does not claim that every optional node is enabled in every custom build.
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
