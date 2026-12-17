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

The active development branch now contains a first working vertical slice:

- A fixed, allowlisted encrypted TCP forwarding Recipe that generates a matched Client and Server configuration pair.
- Input, fixed-topology, and pair checks, plus recursive secret redaction.
- A FastAPI panel API mounted beneath a single installer-generated private URL path.
- An English-only, left-to-right React/Vite panel with administrator login, a beginner Wizard, and a **Logs & Diagnostics** section.
- A bounded, structured, secret-safe diagnostic event store with severity filters and sanitized report copy/download.
- An Ubuntu 24.04+ installer that installs the English-only panel and official WaterWall Core together. It pins Core v1.6.4, supports Linux x64 and ARM64, verifies the official SHA-256 digest and executable version, then creates the restricted panel service.
- An authenticated Core status card/API that displays the verified local release and architecture; the current preview does not yet activate a generated tunnel.
- Persian installation and operating guides under `docs/fa/`, linked above from this README.

**Required panel URL:**

```text
http://SERVER_IP:PORT/PRIVATE_PATH/
```

No domain or DNS record is required. The installer prints the actual address and administrator username at the end of installation. Keep the generated path private.

CI results are attached to [Draft PR #1](https://github.com/hatinati2/WaterWall-Manager2/pull/1) and the [GitHub Actions workflow](https://github.com/hatinati2/WaterWall-Manager2/actions/workflows/unit-tests.yml).

See [Local Development and Panel Deployment](docs/DEVELOPMENT.md) for running the development preview and installing the current panel branch.

### Important limitations

This is a development preview, not a production-qualified networking manager. The HTTP panel does not encrypt passwords or session cookies in transit; restrict its TCP port to trusted source IPs or use a private VPN. The installer does not open firewall rules or activate a tunnel. The official Core binary is installed beside the panel in the same installer run; live Core configuration/deployment remains a separate release gate.

The current Recipe generates two configurations in memory and lets the user download them. It does not install them on VPSs or start a tunnel. The installer verifies the Core release archive SHA-256 and executable version. Exact generated-config acceptance by that binary, managed Core service startup, protocol handshake, application traffic, health, rollback and performance have not been tested.

Diagnostics are in-memory and cleared when the API restarts. Support reports are copied or downloaded by the user; no automatic remote support upload exists. Installer upgrade/uninstall automation, persistent logs, Agents and live deployment remain future work.
