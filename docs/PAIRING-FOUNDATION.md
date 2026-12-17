# Secure server pairing

## Status

Manager 2 can create a signed one-time invitation, validate a copied code, establish an invitation-bound Noise session over the existing panel WebSocket endpoint, verify both Manager signing identities, and store the verified public peer identity on both installations.

The workflow is available in the panel under **Server Pairing**:

1. On the first server, enter the address that the other Manager can reach for this panel and choose the role assigned to the other server.
2. Create the invitation and transfer the code privately. The code is a temporary bearer secret and expires after five minutes.
3. On the second server, paste the code and select **Check invitation**.
4. Obtain the inviter fingerprint through a separate trusted channel. Compare it with the fingerprint shown in the preview and enter the independently confirmed value.
5. Select **Verify fingerprint and connect**. The second Manager opens a WebSocket to the inviter's existing panel port and random path, proves possession of the invitation PSK, and exchanges signed public identity messages.
6. Both installations save only the peer's public signing identity, fingerprint and complementary endpoint roles. No private signing key leaves its owner.

## Security and network boundary

- The WebSocket route is only available below the installer's existing random private panel path and on the already selected panel TCP port. It does not add another listener or fixed port.
- The panel remains direct HTTP by IP. WebSocket therefore uses the ws scheme; HTTP does not encrypt browser credentials or cookies. Restrict panel access to trusted administrator source IPs or a private VPN.
- The pairing payloads themselves are protected by Noise_NNpsk0_25519_ChaChaPoly_BLAKE2s with an invitation-specific PSK derived by HKDF-SHA256. The inviter and joiner additionally sign their identity statements with their local Ed25519 keys.
- The public key is inside the invitation. The signature detects code modification but does not independently prove who sent the code. Compare the fingerprint with the inviter through a separate trusted channel before connecting.
- Invitations expire after five minutes and are consumed atomically after a valid signed pairing request. Wrong PSKs, expired or consumed codes, wrong roles, altered signatures and oversized frames are rejected.
- The WebSocket accepts only the pairing preface, Noise handshake and one encrypted identity request. It has no Core, shell, arbitrary filesystem, firewall, or service-control operations.
- Pairing does not deploy a tunnel, import a partner Core package, start or stop WaterWall, or change firewall/network settings. Use **New Tunnel** and the existing partner-package flow separately.

## Evidence boundary

CI covers the cryptographic invitation foundation, invitation-bound Noise handshake, wrong-PSK and tampered-request rejection, HTTP invitation creation and preview, and the exact private WebSocket path/subprotocol. The installer smoke test also starts two independent Manager 2 HTTP panel processes with separate state directories and performs the complete invitation, fingerprint check, Noise WebSocket exchange, reciprocal peer persistence and replay rejection between them over loopback. This is stronger than an in-process TestClient check, but it is still one CI runner and loopback; it is not evidence of reachability between two independent Internet hosts or a production security review.


## Forget a paired identity

The **Paired servers** list includes **Forget on this server**. This action removes only the selected remote public identity from the local Manager 2 registry. It does not notify or change the other Manager, revoke credentials on that server, stop Core, remove a tunnel, or change network settings. Repeat the action in the other panel to clear both local records.

The Forget action requires an explicit confirmation and returns the local entry to the unpaired state. Do not treat it as a tunnel-removal operation; use **Current tunnel → Remove tunnel from this server** separately when you intend to remove the locally managed Core configuration.
