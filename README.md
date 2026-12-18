# WaterWall Manager 2

**A simple, beginner-first control panel for the official WaterWall networking core.**

The central promise: users explain what they want to achieve, enter only the essential server and port details, choose a recommended method when needed, and let the Manager generate matching configurations for both ends. Ordinary users should not need to understand WaterWall Nodes, graph topology, JSON, or Client/Server pairing rules.

This repository is the new implementation. The previous project, [WaterWall-Manager](https://github.com/hatinati2/WaterWall-Manager), is a technical reference—not the user-experience model to copy.

## Project handoff and product definition

Read these documents before making project changes:

1. [Complete Master Handoff — architecture, history, status, decisions, safety rules, and roadmap](docs/MASTER-HANDOFF.md)
2. [Product Vision and detailed implementation notes](docs/PRODUCT-VISION-AND-HANDOFF.md)

## Persian installation and operation guides

- [راهنمای فارسی نصب پنل Manager 2 و دسترسی با IP:PORT/PATH](docs/fa/manager2-installation.md)
- [فهرست آموزش‌ها و مدل‌های تونل](docs/fa/README.md)
- [Disposable two-host acceptance procedure](docs/TWO-HOST-ACCEPTANCE.md)
- [Secure server pairing](docs/PAIRING-FOUNDATION.md)

All software surfaces are English-only: the web panel, installer, wizard, application messages, validation errors, notifications, logs, and generated UI text. Persian is reserved for the separate documentation section under `docs/fa/`.

## Installation and updates

### Supported installation environment

- Ubuntu 24.04 or newer.
- Linux x64 or ARM64.
- Git, curl, Python 3.11 or newer, Node.js 20 or newer, and npm must already be installed.
- The installer does not install missing operating-system packages.

### Fresh installation

Run this command on a supported server:

```bash
curl -fsSL https://raw.githubusercontent.com/hatinati2/WaterWall-Manager2/main/scripts/install.sh | sudo bash
```

The installer interactively asks you to choose an available HTTP panel TCP port and set the administrator credentials. It does not silently select a replacement port. At the end, it prints the panel URL in this form:

```text
http://SERVER_IP:PORT/PRIVATE_PATH/
```

Save the generated URL securely. The installer intentionally refuses to overwrite an existing Manager 2 installation. Do not run the installation command again to update an installed server.

### Update an existing installation

For a server that already has Manager 2 installed with the supported installer, run:

```bash
curl -fsSL https://raw.githubusercontent.com/hatinati2/WaterWall-Manager2/main/scripts/update.sh | sudo bash
```

Run the update command separately on **each server**. By default, it updates the application from the `main` branch. The updater validates the existing installation, checks the updated panel locally, and restores the previous application files if the update health check fails.

The updater preserves the administrator credentials, panel port, private URL path, session signing secret, WaterWall Core binary and manifest, Core runtime files, and systemd service definitions. It restarts the Manager 2 panel only when that panel was active before the update. It does **not** update or restart the WaterWall Core service, modify firewall rules, or change host networking. In-memory Diagnostics are cleared when the panel process restarts.

### Network security

The panel uses direct HTTP by IP. HTTP does not encrypt administrator passwords or session cookies in transit. Restrict the panel TCP port to trusted administrator IP addresses or access it through a private VPN. The installer does not open firewall ports automatically.

See [Local Development and Panel Deployment](docs/DEVELOPMENT.md) and the [Persian installation guide](docs/fa/manager2-installation.md) for additional details.

## Authoritative technical sources

- [Official WaterWall Core](https://github.com/radkesvat/WaterWall)
- [Official WaterWall documentation](https://radkesvat.github.io/WaterWall-Docs/)
- [Official documentation source repository](https://github.com/radkesvat/WaterWall-Docs)

The official Core and documentation define what WaterWall can do. Manager 2 must not invent Node types, parameters, defaults, combinations, or protocol behavior.

## Product principles

1. **Simple by default.** Begin with the user's goal, not a technical Node palette.
2. **Hide complexity, do not remove correctness.** Each supported method is an internally validated, versioned Recipe.
3. **Generate both endpoints together.** Client and Server configuration must be a matched pair.
4. **Never invent arbitrary Node combinations.** Only documented, source-backed, tested topologies are offered.
5. **Be honest about evidence.** Static validation, exact Core-build support, service startup, protocol handshake, real traffic, and production readiness are different things.
6. **Protect existing systems.** Never take over unrelated WaterWall installations or change live systems without explicit authorization.

## Current implementation status

The first encrypted TCP forwarding vertical slice is merged into `main` (squash merge of [PR #1](https://github.com/hatinati2/WaterWall-Manager2/pull/1)). The modular Recipe engine is merged into the current `main` branch:

- A versioned, allowlisted module registry and paired-chain composer. Client layers are composed in declared order; Server counterparts are composed in reverse order and validated as one matched pair.
- The original encrypted TCP forwarding Recipe remains available unchanged for existing installations and partner packages.
- A third `udp.encrypted-forward` Recipe provides encrypted UDP datagram forwarding through paired `UdpListener`/`UdpConnector` and `EncryptionClient`/`EncryptionServer` nodes. It is reviewed against the exact official v1.6.4 Core source and has an isolated datagram roundtrip smoke test; UDP delivery remains best-effort.
- A second `tcp.mux-encrypted-forward` Recipe combines Multiplexing (Mux) and WaterWall AEAD Encryption. It uses only the official v1.6.4 Core nodes and keeps all listener binds and ports operator-selected.
- The authenticated module catalog distinguishes ready modules from Core-supported modules whose Manager 2 integration is still pending. TLS remains pending secure certificate/private-key provisioning; Half-Duplex remains pending validated two-direction path composition.
- Input, fixed-topology, and pair checks, plus recursive secret redaction.
- A FastAPI panel API mounted beneath a single installer-generated private URL path.
- An English-only, left-to-right React/Vite panel with administrator login, a beginner Wizard, and a **Logs & Diagnostics** section.
- A bounded, structured, secret-safe diagnostic event store with severity filters and sanitized report copy/download.
- An Ubuntu 24.04+ installer that installs the English-only panel and official WaterWall Core together. It pins Core v1.6.4, supports Linux x64 and ARM64, verifies the official SHA-256 digest and executable version, then creates the restricted panel service.
- A rollback-safe in-place application updater that validates an existing installation, rebuilds the panel and Python environment, preserves administrator/panel settings and Core runtime files, and restores the previous app if the local health check fails.
- An authenticated Core status card/API and local lifecycle controls. The panel applies only the selected local endpoint, starts its managed Core service, and supports Start/Stop/Restart.
- A **Current tunnel** management section shows the locally applied Recipe and endpoint values, loads them back into the Wizard for editing, and safely stops/removes the local Manager 2 tunnel files with rollback attempts on failure. The partner endpoint on the other server must still be changed or removed separately. Each Manager 2 installation currently manages one local tunnel configuration at a time; it does not yet support multiple concurrent tunnels per server.
- A **Server Pairing** workflow creates short-lived one-time invitations, requires independent out-of-band fingerprint confirmation, and exchanges signed public identities over a Noise-protected WebSocket route on the existing panel port/path. **Forget on this server** removes only the selected peer identity from the local registry; repeat on the other installation to clear both records. Pairing does not configure, deploy, or control the Core tunnel.
- A strict partner-package workflow: download the matching other-side package from the first panel, transfer it privately, and import it in Manager 2 on the second server. Imported topology and values are revalidated against the allowlisted Recipe.
- Isolated Core CI coverage exercises the Mux + Encryption Recipe with two independent official v1.6.4 Core processes and a byte-exact application payload roundtrip. The installer smoke also exercises encrypted UDP datagrams, including an empty datagram and binary payloads, through two official Core processes on loopback. The separate two-panel integration continues to verify the original encrypted TCP Recipe, cross-panel session rejection, partner import, Start/Restart/Stop, and sanitized diagnostics. These loopback tests are not two-VPS/public-WAN acceptance tests.
- A second CI integration test now starts two independent Manager 2 HTTP panel processes with separate private paths, administrator credentials, session secrets and runtime directories. Panel A uses its installed Core systemd service and root-owned restricted broker; Panel B imports the actual partner package and manages a second official Core process with a fixed-action test controller. The test verifies cross-panel session rejection, encrypted application traffic, restart/stop and sanitized diagnostic exports.
- Persian installation and operating guides under `docs/fa/`, including separate guides for standard TCP forwarding, Mux + Encryption, and encrypted UDP forwarding.

**Required panel URL:**

```text
http://SERVER_IP:PORT/PRIVATE_PATH/
```

No domain or DNS record is required. The installer prints the actual address and administrator username at the end of installation. Keep the generated path private.

The first feature and two-panel CI integration are both merged into `main`: [feature PR #1](https://github.com/hatinati2/WaterWall-Manager2/pull/1) and [two-panel test PR #2](https://github.com/hatinati2/WaterWall-Manager2/pull/2). See the [GitHub Actions workflow](https://github.com/hatinati2/WaterWall-Manager2/actions/workflows/unit-tests.yml).

See [Local Development and Panel Deployment](docs/DEVELOPMENT.md) for running the development preview and installing the current panel branch.

### Important limitations

The current modular catalog enables only the reviewed Encryption and Mux layers. TLS and Half-Duplex are shown as integration pending and are not executable choices yet. This is a development preview, not a production-qualified networking manager. The HTTP panel does not encrypt passwords or session cookies in transit; restrict its TCP port to trusted source IPs or use a private VPN. The installer does not open firewall rules or change host networking. The second server is still reached by a user-mediated package transfer; there is no SSH Agent or automatic remote deployment yet.

The two-panel CI integration runs on one disposable Ubuntu runner over loopback. Panel A is installed normally and uses the real systemd service/broker. Panel B is a separate HTTP process with independent authentication and runtime state; its Core lifecycle uses a fixed-action test controller, not a second installed systemd service. Both endpoints run independent official v1.6.4 Core processes and carry byte-exact application data through the encrypted TCP chain. The same integration now checks invitation-bound Pairing, reciprocal public identity persistence, one-time invitation replay rejection, and the local-only Forget behavior on both Managers while proving that forgetting peer identities does not interrupt the active Core tunnel. This is stronger than a single-panel/manual-peer test, but it is not two VPSs, a public-WAN/provider-firewall test, or production qualification. Remote reachability, firewall/provider policy, long-duration health and performance remain unverified.

Diagnostics are in-memory and cleared when the API restarts. Support reports are copied or downloaded by the user; no automatic remote support upload exists. Automated uninstall and backup/restore, persistent logs, Agents and live deployment remain future work. The updater is an operator-run, per-server application update; it does not update or restart the WaterWall Core service or perform remote deployment.
