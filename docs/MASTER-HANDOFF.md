# WaterWall Manager 2 — Complete Master Handoff

**Purpose:** This is the canonical project-memory and continuation document. A future assistant should read it before doing any work.
**Project repository:** https://github.com/hatinati2/WaterWall-Manager2
**Predecessor/reference repository:** https://github.com/hatinati2/WaterWall-Manager
**Official runtime:** https://github.com/radkesvat/WaterWall
**Official documentation:** https://radkesvat.github.io/WaterWall-Docs/
**Official documentation source repository:** https://github.com/radkesvat/WaterWall-Docs
**Owner:** hatinati2
**Status date:** 2026-12-17
**Language policy:** Source code, product UI, installer, logs, notifications, validation errors, and generated application text must be English-only and left-to-right. Persian is reserved for user-facing documentation in `docs/fa/`. Keep technical handoffs in English.

---

# Latest verified implementation snapshot — 2026-12-17

The first encrypted TCP forwarding vertical slice is merged into `main` by squash merge:
- Feature PR: [PR #1](https://github.com/hatinati2/WaterWall-Manager2/pull/1)
- Merge commit: `b4e9c255374160402b38e9be2ca0c713f457ca3f`
- The PR-head CI run before merge passed all three jobs: backend tests, frontend build and installer smoke.

Additional two-panel integration coverage is being validated in Draft [PR #2](https://github.com/hatinati2/WaterWall-Manager2/pull/2), branch `test/two-manager-authenticated-core-roundtrip`, current tested head `c93cbb12a4b275e9d847c32ff0cda164afc36f8b`.

Implemented in `main`:
- Fixed allowlisted Recipe registry and `tcp.encrypted-forward` generator for paired Client/Server configs.
- Strict partner package schema that regenerates and validates the canonical Recipe pair before importing a target side.
- Goal-first English/LTR panel with role selection, Apply & Start on this server, partner package download/import, Core status and local Start/Stop/Restart controls.
- FastAPI API under the installer-generated private path; single-admin scrypt auth, signed session, CSRF, Host/Origin checks and bounded login throttling.
- Local Core runtime configuration stored atomically with rollback of previous files if application/start fails.
- Dedicated unprivileged Core systemd unit for the current `tcp.encrypted-forward` Recipe, plus a root-owned Unix-socket controller restricted to the Manager2 service UID and four fixed actions: status/start/stop/restart. The current Recipe uses ordinary TCP nodes and listener ports 1024 or higher. Recipes that need privileged ports or packet-level nodes such as `TunDevice` must declare and test their additional privileges separately; do not make all Core processes root by default. The panel itself has no sudo rule and retains `NoNewPrivileges=true`.
- One-run Ubuntu 24.04+ installer that provisions panel and official WaterWall Core v1.6.4 (Linux x64/ARM64), verifies published SHA-256 and executable version, and creates the private panel path.
- Secret-safe Logs & Diagnostics with manual sanitized export/copy.
- Persian documentation under `docs/fa/`, linked from root README.

Latest CI for the two-panel integration PR:
- Workflow [50122507600](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50122507600) completed successfully.
- Backend tests passed.
- Frontend production build passed.
- Full Ubuntu installer smoke passed, including the original isolated Core roundtrip and the new two-panel integration.
- The smoke log explicitly reported: `Two-panel integration passed: separate HTTP processes and sessions, partner import, independent Core processes, encrypted TCP payload, restart/stop controls, and sanitized diagnostics.`
- The test runs on one disposable Ubuntu runner and uses loopback. Panel A is installed through the real installer and uses its systemd Core service and root-owned socket broker. Panel B is a second independent unprivileged HTTP process with its own random path, admin credentials, session signing secret and runtime directory. It imports the exact partner package via its authenticated API and runs a second official v1.6.4 Core process through a fixed-action test-only process controller. Panel A's session cookie is rejected by Panel B; both Core processes carry a byte-exact payload through the encrypted TCP chain. Panel B restart/stop and sanitized Diagnostics exports are checked.
- This is not a two-systemd-installation test: Panel B's Core controller is test-only. It is also not a two-VPS/public-WAN/provider-firewall or production test.

Mandatory public panel URL shape: `http://SERVER_IP:PORT/PRIVATE_PATH/`. HTTP is plaintext. The installer explicitly warns and does not change firewall rules; restrict the panel port to trusted source IPs or use a private VPN. The random path is sensitive and Uvicorn access logging is disabled. The user explicitly requires direct-IP HTTP and this is not negotiable; do not add mandatory HTTPS/domain/DNS/reverse-proxy dependencies.

Not yet implemented/proven:
- Automatic SSH/Agent deployment of the partner endpoint. The user transfers the package to the second server and imports it in that server's Manager2 panel.
- Real two-VPS end-to-end testing over public/provider networks; current successful data-path tests use loopback on a single disposable runner.
- A second independently installed Manager 2 systemd service in the two-panel CI test. Panel B runs as the dedicated unprivileged service account but has a test-only fixed-action Core process controller.
- Long-duration health, performance, upgrade/uninstall qualification, persistent Diagnostics, or automatic remote support upload.
- Any firewall, NAT, route, sysctl, interface or unrelated WaterWall service changes.

Do not conflate Core service startup with real remote-network reachability. CI proves the pinned Core binary accepts this Recipe and carries actual TCP application data in isolated tests. It does not prove a production two-VPS deployment. Do not expose the HTTP panel to untrusted networks. PR #1 is merged; do not claim remote-host acceptance until an isolated two-host network test has actually been run.

# PART A — THE MOST IMPORTANT PRODUCT REQUIREMENT

# PART A — THE MOST IMPORTANT PRODUCT REQUIREMENT

## A1. The owner does not want another professional-only panel

The owner created WaterWall-Manager (Manager 1) with the assistant, based on the official WaterWall Core and official WaterWall documentation.
