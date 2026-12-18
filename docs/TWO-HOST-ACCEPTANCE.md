# Disposable Two-Host Acceptance Test

## Purpose and evidence boundary

This procedure verifies the currently supported Manager 2 partner-package workflow across **two independent disposable Linux hosts** and a controlled, routable network. It uses the real installed WaterWall Core processes and sends byte-exact application payloads through the selected Recipe.

This procedure is not a CI test and has **not** been run as part of this repository change. The existing GitHub Actions integrations run on one runner and use loopback; they are not evidence of two independent machines, public-WAN reachability, provider firewall behavior, or production readiness.

Use only fresh test hosts that do not carry production traffic. Do not run this procedure on the owner's existing VPS installations or any other live server without separate, explicit authorization for the exact hosts and actions.

## Requirements

- Two separate disposable Ubuntu 24.04 or newer hosts, called **Server A** and **Server B**.
- Supported Linux x64 or ARM64 architecture on each host.
- Manager 2 and its pinned official WaterWall Core installed independently on both hosts.
- Administrator access to both panels through trusted source IPs or a private VPN. The panel URL remains direct HTTP by IP; HTTP does not encrypt credentials or session cookies.
- A controlled network path from Server A to the selected WaterWall listener on Server B.
- A controlled network path from Server B to Server A's existing panel TCP port for the WebSocket pairing exchange. Pairing reuses the panel's selected port and private path; it does not add a listener port.
- Test-only TCP and/or UDP ports selected by the operator for each Recipe under test. Listener ports must be in the supported unprivileged range.
- A private transfer channel for the partner package. The package contains shared encryption material and must not be uploaded to a public issue or repository.

Manager 2 does not open firewall ports or change routes. Before testing, an operator must make only the selected WaterWall listener reachable from Server A, preferably allowing only Server A's source address. Keep both management panel ports restricted to administrator source IPs.

## Pair the two Manager 2 installations

Complete this step before configuring the Core tunnel.

1. Confirm that Server B can reach Server A's existing panel IP and the TCP port selected when Manager 2 was installed. Use a private VPN or a trusted management network. The pairing workflow does not open a firewall port. Do not expose the HTTP panel to the whole Internet.
2. On Server A, open **Server Pairing**. Enter the IP address or hostname that Server B can use to reach this panel. Enter the host only; Manager 2 reuses this panel's existing port and random private path.
3. Choose the role that Server B is intended to receive. For example, when Server A is intended to be the Client in the later tunnel, assign Server B the Server role.
4. Select **Create one-time invitation**. The invitation expires after five minutes. It is a temporary bearer secret.
5. Transfer the entire WWM2 code from A to B through a trusted private channel. Do not paste it into public issues, untrusted chats, tickets or logs.
6. On Server B, open **Server Pairing**, paste the code and select **Check invitation**. This validates the signature, target, assigned role and expiry before connecting.
7. Compare the inviter fingerprint shown on Server B with the fingerprint shown on Server A using a separate trusted channel, such as a voice call or a previously authenticated management channel. Do not trust the fingerprint copied inside the invitation as independent confirmation.
8. Enter the independently confirmed fingerprint exactly, then select **Verify fingerprint and connect**.
9. Confirm that each panel lists the other Manager under **Paired servers** and that the local/peer roles are complementary.

The WebSocket handshake reuses Server A's existing panel TCP port under the random private panel path. No extra listener port is required. The panel still uses direct HTTP by IP: HTTP does not encrypt administrator credentials, cookies or the invitation API request. Use a private VPN/trusted management network and restrict the panel port to the administrators and the other test host that need access.

A successful pairing records only public Manager identities and endpoint-role metadata. It does not configure or start a WaterWall Core tunnel, copy a Core package, or grant shell/remote service-control access. Continue with the **New Tunnel** steps below and the existing private partner-package transfer separately.

**One-time behavior:** a successfully used invitation cannot be replayed. A failed fingerprint confirmation does not consume the invitation. If an invitation expires or a pairing attempt fails after the secure exchange begins, create a fresh invitation on Server A and use a new code.

**Current peer lifecycle:** the **Paired servers** list provides **Forget on this server**. It removes only the selected remote public identity from the local installation. It does not notify the other Manager; repeat the action in both panels to clear both records. Forget does not stop Core or remove a tunnel. Use **Current tunnel → Remove tunnel from this server** separately on each side when cleaning up the test.

## Prepare a loopback-only test service on Server B

The test helper is included in the repository at:

/opt/waterwall-manager2/source/scripts/tests/tcp_payload_probe.py

Use that installed path after confirming it exists. Alternatively, use the same file from a trusted checkout of this repository.

Choose a loopback bind address and a free test-service port on Server B. The helper rejects non-loopback bind addresses, so the temporary echo service cannot be exposed on a public interface.

On Server B, set the values to the choices made for this disposable test, then start the echo service in a dedicated terminal:

~~~bash
TEST_SERVICE_BIND_ADDRESS='<chosen loopback address>'
TEST_SERVICE_PORT='<chosen free TCP port>'

python3 /opt/waterwall-manager2/source/scripts/tests/tcp_payload_probe.py \
  serve \
  --bind-address "$TEST_SERVICE_BIND_ADDRESS" \
  --port "$TEST_SERVICE_PORT"
~~~

Keep this process running during the test. In the Server B panel, the **Final service address** and **Final service port** must point to this same loopback address and test-service port. Do not use wildcard addresses such as 0.0.0.0 or :: as the connector destination; those are listener bind addresses, not destinations.

## Configure and test the standard encrypted TCP Recipe

1. In the Server A panel, open **New Tunnel**, choose local role **Client**, and select **Standard encrypted forwarding**.
2. Enter the routable address of Server B and the operator-selected WaterWall listener port on B.
3. Choose the Server listener bind address and port on B. The bind address is operator-selected; allow only Server A through the surrounding network policy.
4. Set **Final service address/port** to the loopback echo service started on Server B.
5. Choose the Client listener bind address and port on A. For this test, a loopback bind on A is recommended because the probe runs locally on A.
6. Select **Apply & Start on This Server** on A.
7. Download the partner package and transfer it privately to B.
8. In the Server B panel, import the partner package. Confirm that the local Core service reports active on both panels.

On Server A, run the payload probe against the Client listener configured above. Set every value explicitly:

~~~bash
PROBE_SCRIPT='/opt/waterwall-manager2/source/scripts/tests/tcp_payload_probe.py'
CLIENT_TEST_ADDRESS='<Client listener address reachable from this test process on A>'
CLIENT_TEST_PORT='<Client listener port selected on A>'
TEST_CONNECTIONS='<number of simultaneous test connections>'
TEST_PAYLOAD_BYTES='<payload size in bytes per connection>'

python3 "$PROBE_SCRIPT" probe \
  --target-address "$CLIENT_TEST_ADDRESS" \
  --target-port "$CLIENT_TEST_PORT" \
  --connections "$TEST_CONNECTIONS" \
  --payload-bytes "$TEST_PAYLOAD_BYTES"
~~~

A successful result prints PASS and confirms that every connection returned its exact binary payload. The probe limits each run to 32 concurrent TCP connections and 1 MiB per connection. For the standard Recipe, start with one connection, then optionally repeat with several concurrent connections.

## Repeat with Mux + Encryption

After completing the standard Recipe test:

1. Remove the local tunnel from both disposable panels using **Remove tunnel from this server**. Confirm that each local Core is no longer configured.
2. Create a new tunnel on A and select **Multiplex concurrent connections (Mux)**. Keep the same operator-selected endpoints and test-service destination.
3. Apply on A, transfer the newly generated partner package privately, and import it on B.
4. Run the same payload probe with a connection count greater than one. For example, use 16 simultaneous connections if that fits the test host resources; select the value explicitly.

Both sides must use the same Recipe. The partner package generated for one Recipe must not be reused for another.

## Test encrypted UDP forwarding

Run this section on the same two disposable hosts after the TCP/Mux checks, or as a separate clean test after removing the previous Recipe from both panels.

### Prepare a loopback-only UDP echo service on Server B

The UDP helper is included at:

`/opt/waterwall-manager2/source/scripts/tests/udp_payload_probe.py`

Choose an explicit IPv4 or IPv6 loopback address and a free UDP service port on Server B. The helper rejects non-loopback bind addresses, so the temporary echo service cannot be exposed on a public interface.

On Server B, enter the values you selected and start the service in a dedicated terminal:

~~~bash
UDP_PROBE_SCRIPT='/opt/waterwall-manager2/source/scripts/tests/udp_payload_probe.py'
UDP_ECHO_BIND_ADDRESS='<chosen loopback address>'
UDP_ECHO_PORT='<chosen free UDP service port>'

python3 "$UDP_PROBE_SCRIPT" serve \
  --bind-address "$UDP_ECHO_BIND_ADDRESS" \
  --port "$UDP_ECHO_PORT"
~~~

Keep this process running during the test. In the Server B panel, set **Final service address** to the same loopback address and **Final service port** to the selected echo port. Do not use wildcard values such as `0.0.0.0` or `::` as a Connector destination.

### Configure Encrypted UDP forwarding

1. On Server A, open **New Tunnel**, choose local role **Client**, and select **Encrypted UDP forwarding** in **Connection handling**.
2. Enter the routable address of Server B and choose the UDP transport listener bind address and port on B.
3. Set **Final service address/port** to the loopback UDP echo service on B.
4. Choose the UDP Client listener bind address and port on A. A loopback bind on A is suitable when the probe runs locally on A.
5. Apply the Client side on A, download the partner package and transfer it privately to B.
6. Import the package in the Server B panel and confirm that the local Core service reports active on both panels.

The selected WaterWall transport listener on B is UDP for this Recipe. Make only that selected UDP port reachable from Server A, preferably restricted to A's source address. Manager 2 does not open firewall rules automatically. Pairing continues to use the existing TCP panel listener; it does not use this UDP transport port.

### Probe the UDP Client listener

On Server A, run the UDP helper against the Client listener address and port selected in the panel. Every address and port below is an explicit operator input:

~~~bash
UDP_PROBE_SCRIPT='/opt/waterwall-manager2/source/scripts/tests/udp_payload_probe.py'
CLIENT_UDP_ADDRESS='<Client UDP listener address reachable from this process on A>'
CLIENT_UDP_PORT='<Client UDP listener port selected on A>'
TEST_DATAGRAMS='<number of binary datagrams to send>'
TEST_PAYLOAD_BYTES='<payload bytes per binary datagram, within the tested limit>'

python3 "$UDP_PROBE_SCRIPT" probe \
  --target-address "$CLIENT_UDP_ADDRESS" \
  --target-port "$CLIENT_UDP_PORT" \
  --datagrams "$TEST_DATAGRAMS" \
  --payload-bytes "$TEST_PAYLOAD_BYTES" \
  --timeout-seconds '<timeout in seconds>' \
  --retries '<number of probe retries>'
~~~

The probe always sends one empty datagram as well as the requested uniquely tagged binary datagrams. It compares every returned datagram byte-for-byte, counts retries and duplicate echoes, and prints PASS only when each expected datagram is echoed exactly. Retries belong to the acceptance helper only; they do not add retransmission or delivery guarantees to the WaterWall Recipe. Record both retries used and duplicate echoes.

The reviewed Recipe limits each plaintext datagram to 16,356 bytes. Start with a modest payload (for example, below the path MTU) before testing larger datagrams. Large UDP datagrams may be fragmented or dropped by the network even when they fit the Core frame limit. This Recipe does not split oversized datagrams.

UDP is best-effort: the network may lose, duplicate or reorder datagrams. A successful probe demonstrates the exact roundtrip for the datagrams observed in this test and network path only; it does not establish reliable delivery, ordering, throughput under load or general Internet reachability.

## Restart and recovery checks


On disposable hosts only, restart one local Core service at a time using its own panel's **Restart** control. Wait for the panel to report active, then rerun the payload probe. Repeat on the other host.

For a controlled negative test, stop the Server B Core service and confirm that the payload probe fails. Start it again and confirm that the same probe passes. Do not perform this interruption on production services.

The panel's active service state is not, by itself, proof of application traffic. Record the payload-probe result separately.

## Cleanup

1. Remove the local tunnel from Server A's panel.
2. Remove the local tunnel from Server B's panel.
3. Stop the temporary TCP and/or UDP echo service(s) with Ctrl+C.
4. Delete the transferred partner-package file from both hosts and from any temporary transfer location.
5. In Server A, select **Forget on this server** for Server B, then repeat in Server B for Server A. Confirm that both **Paired servers** lists are empty.
6. Confirm that the selected test listeners are no longer active.

## Record the result

Record only non-secret evidence:

- Date and test operator.
- Manager 2 commit/version and installed Core version on each host.
- Architecture of each host.
- Recipe tested.
- For TCP/Mux: number of concurrent connections and payload size. For UDP: number of datagrams, payload size, probe retries used, and duplicate echoes observed.
- Whether exact TCP payload or UDP datagram roundtrip passed before and after each restart.
- Whether the controlled stop/recovery test behaved as expected.
- Any provider/network limitations encountered.

Do not record panel private paths, administrator credentials, partner packages, encryption secrets, session cookies, or raw Core configuration.

A successful run of this procedure demonstrates the selected Recipe's application-payload roundtrip between the two tested disposable hosts and the tested network path only. It does not establish broad Internet reachability, sustained performance, scalability, security certification, or production readiness.
