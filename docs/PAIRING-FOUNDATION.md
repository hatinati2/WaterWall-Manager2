# Secure server-pairing foundation

## Status

The first backend foundation for Phase 5 is implemented in Manager 2, but it is not exposed in the panel and does not yet connect two servers. It provides:

- A stable per-installation Manager UUID and Ed25519 signing identity.
- Owner-only local storage under the Manager 2 private state directory.
- A signed, short-lived WWM2 invitation code bound to the inviter's panel endpoint and the remote endpoint role.
- An invitation-specific 32-byte PSK derived with HKDF-SHA256.
- A local SQLite registry that stores the token hash and derived PSK, never the invitation token in plaintext.
- Atomic one-time invitation consumption, including concurrent-use protection.

This foundation does not start a listener, open a firewall port, connect to another panel, import or deploy a tunnel, control Core, or change systemd/network configuration.

## Intended beginner flow

1. On the first panel, the administrator chooses the reachable IP address or hostname for that panel and the role the other server should receive.
2. Manager 2 creates a short-lived signed invitation code. The panel's existing operator-selected HTTP port and random private path are used; a new fixed network port is not introduced.
3. The administrator transfers the entire code privately to the second server.
4. The second panel verifies the signature, endpoint, role and expiry before it attempts any network connection. It shows the inviter fingerprint. The signature detects changes to the code, but the public key is carried inside the code itself; compare the fingerprint with the inviter through a separate trusted channel when identity confirmation is required. Transfer the code itself through a trusted private channel.
5. The panels exchange only public identity material and a proof of local private-key possession over an invitation-bound encrypted channel.
6. Each side stores only its local private key. The remote peer is associated with its verified public identity.
7. Pairing alone does not grant arbitrary command execution or automatically deploy/start a tunnel. Any later deployment permission and endpoint operation remain separately scoped and explicit.

## Planned transport boundary

The next implementation increment will use a WebSocket route below the existing random panel path and the existing user-selected panel TCP port. It will not add another listener port. Because the owner requires direct HTTP by IP, the WebSocket URL will use the ws scheme; after the handshake begins, pairing payloads must be protected by the invitation-derived Noise PSK. HTTP itself remains unencrypted, so panel access must still be restricted to trusted administrator source IPs or a VPN.

The transport may process only one exact pairing-bootstrap operation after Noise authentication. Unknown invitations, wrong PSKs, expired/consumed codes, duplicate fields, oversized frames, replayed exchanges and mismatched identities must fail closed. No firewall rules are created or changed automatically.

## Evidence boundary

The current code is a local backend foundation with unit tests. It has not yet been connected through a WebSocket between two independent Manager 2 installations. It is not evidence of remote reachability or completed two-server onboarding. Do not describe the pair as connected until the later transport exchange and peer-profile persistence are implemented and tested.
