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

All software surfaces are English-only: the web panel, installer, wizard, application messages, validation errors, notifications, logs, and generated UI text. Persian is reserved for the separate documentation section under `docs/fa/`.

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

The first encrypted TCP forwarding vertical slice is merged into `main` (squash merge of [PR #1](https://github.com/hatinati2/WaterWall-Manager2/pull/1)):

- A fixed-topology, allowlisted encrypted TCP forwarding Recipe that generates a matched Client and Server pair while accepting user-selected bind IPs and independent listener/transport/service ports.
- Input, fixed-topology, and pair checks, plus recursive secret redaction.
- A FastAPI panel API mounted beneath a single installer-generated private URL path.
- An English-only, left-to-right React/Vite panel with administrator login, a beginner Wizard, and a **Logs & Diagnostics** section.
- A bounded, structured, secret-safe diagnostic event store with severity filters and sanitized report copy/download.
- An Ubuntu 24.04+ installer that installs the English-only panel and official WaterWall Core together. It pins Core v1.6.4, supports Linux x64 and ARM64, verifies the official SHA-256 digest and executable version, then creates the restricted panel service.
- A rollback-safe in-place application updater that validates an existing installation, rebuilds the panel and Python environment, preserves administrator/panel settings and Core runtime files, and restores the previous app if the local health check fails.
- An authenticated Core status card/API and local lifecycle controls. The panel applies only the selected local endpoint, starts its managed Core service, and supports Start/Stop/Restart.
- A strict partner-package workflow: download the matching other-side package from the first panel, transfer it privately, and import it in Manager 2 on the second server. Imported topology and values are revalidated against the allowlisted Recipe.
- Isolated CI coverage with two independent official v1.6.4 Core processes, an encrypted TCP byte-exact payload roundtrip, and Start/Restart/Stop controls.
- A second CI integration test now starts two independent Manager 2 HTTP panel processes with separate private paths, administrator credentials, session secrets and runtime directories. Panel A uses its installed Core systemd service and root-owned restricted broker; Panel B imports the actual partner package and manages a second official Core process with a fixed-action test controller. The test verifies cross-panel session rejection, encrypted application traffic, restart/stop and sanitized diagnostic exports.
- Persian installation and operating guides under `docs/fa/`, linked above from this README.

**Required panel URL:**

```text
http://SERVER_IP:PORT/PRIVATE_PATH/
```

No domain or DNS record is required. The installer prints the actual address and administrator username at the end of installation. Keep the generated path private.

The first feature and two-panel CI integration are both merged into `main`: [feature PR #1](https://github.com/hatinati2/WaterWall-Manager2/pull/1) and [two-panel test PR #2](https://github.com/hatinati2/WaterWall-Manager2/pull/2). See the [GitHub Actions workflow](https://github.com/hatinati2/WaterWall-Manager2/actions/workflows/unit-tests.yml).

See [Local Development and Panel Deployment](docs/DEVELOPMENT.md) for running the development preview and installing the current panel branch.

### Important limitations

This is a development preview, not a production-qualified networking manager. The HTTP panel does not encrypt passwords or session cookies in transit; restrict its TCP port to trusted source IPs or use a private VPN. The installer does not open firewall rules or change host networking. The second server is still reached by a user-mediated package transfer; there is no SSH Agent or automatic remote deployment yet.

The two-panel CI test runs on one disposable Ubuntu runner over loopback. Panel A is installed normally and uses the real systemd service/broker. Panel B is a separate HTTP process with independent authentication and runtime state; its Core lifecycle uses a fixed-action test controller, not a second installed systemd service. Both endpoints run independent official v1.6.4 Core processes and carry byte-exact application data through the encrypted TCP chain. This is stronger than a single-panel/manual-peer test, but it is not two VPSs, a public-WAN/provider-firewall test, or production qualification. Remote reachability, firewall/provider policy, long-duration health and performance remain unverified.

Diagnostics are in-memory and cleared when the API restarts. Support reports are copied or downloaded by the user; no automatic remote support upload exists. Automated uninstall and backup/restore, persistent logs, Agents and live deployment remain future work. The in-place updater has isolated CI coverage but has not yet been run against the owner's VPS installations.
