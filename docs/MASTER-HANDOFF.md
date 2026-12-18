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

The two-panel integration test is also merged into `main`:
- Test PR: [PR #2](https://github.com/hatinati2/WaterWall-Manager2/pull/2)
- Squash merge commit: `5383594ba1dfbf7933fa70e7cdcce67fc6a6bd46`
- Integration-test code head `c93cbb12a4b275e9d847c32ff0cda164afc36f8b` passed all three CI jobs in [workflow 50122507600](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50122507600).
- The README/handoff-only follow-up also passed all three jobs in [workflows 50123066541](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50123066541) and [50123074220](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50123074220).
- Post-merge CI is running for the merge commit in [workflow 50123858740](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50123858740).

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

Latest integration CI evidence:
- Backend tests passed.
- Frontend production build passed.
- Full Ubuntu installer smoke passed, including the original isolated Core roundtrip and the new two-panel integration. In completed workflow [50122507600](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50122507600), the log explicitly reported: `Two-panel integration passed: separate HTTP processes and sessions, partner import, independent Core processes, encrypted TCP payload, restart/stop controls, and sanitized diagnostics.`
- The test runs on one disposable Ubuntu runner and uses loopback. Panel A is installed through the real installer and uses its systemd Core service and root-owned socket broker. Panel B is a second independent unprivileged HTTP process with its own random path, admin credentials, session signing secret and runtime directory. It imports the exact partner package via its authenticated API and runs a second official v1.6.4 Core process through a fixed-action test-only process controller. Panel A's session cookie is rejected by Panel B; both Core processes carry a byte-exact payload through the encrypted TCP chain. Panel B restart/stop and sanitized Diagnostics exports are checked.
- This is not a two-systemd-installation test: Panel B's Core controller is test-only. It is also not a two-VPS/public-WAN/provider-firewall or production test.

Mandatory public panel URL shape: `http://SERVER_IP:PORT/PRIVATE_PATH/`. HTTP is plaintext. The installer explicitly warns and does not change firewall rules; restrict the panel port to trusted source IPs or use a private VPN. The random path is sensitive and Uvicorn access logging is disabled. The user explicitly requires direct-IP HTTP and this is not negotiable; do not add mandatory HTTPS/domain/DNS/reverse-proxy dependencies.

Not yet implemented/proven:
- Automatic SSH/Agent deployment of the partner endpoint. The user transfers the package to the second server and imports it in that server's Manager2 panel.
- Real two-VPS end-to-end testing over public/provider networks; current successful data-path tests use loopback on a single disposable runner.
- A second independently installed Manager 2 systemd service in the two-panel CI test. Panel B runs as the dedicated unprivileged service account but has a test-only fixed-action Core process controller.
- Automated uninstall, backup/restore, live-VPS upgrade verification, long-duration health/performance qualification, persistent Diagnostics, or automatic remote support upload. The in-place panel updater has isolated CI coverage, but has not yet been executed on the owner's existing VPS installations.
- Any firewall, NAT, route, sysctl, interface or unrelated WaterWall service changes.

Do not conflate Core service startup with real remote-network reachability. CI proves the pinned Core binary accepts this Recipe and carries actual TCP application data in isolated tests. It does not prove a production two-VPS deployment. Do not expose the HTTP panel to untrusted networks. PR #1 is merged; do not claim remote-host acceptance until an isolated two-host network test has actually been run.

## Implemented update — Recipe 1.1.0 (PR #4 merged)

The public-entry listener update is merged into `main`:
- PR: [#4 — Allow configurable public listeners on both tunnel endpoints](https://github.com/hatinati2/WaterWall-Manager2/pull/4)
- Merge commit: `ce66873b700085e75f8f0471dd8ee20366529539`
- Recipe version: `1.1.0`

Implemented behavior:
- The Client listener bind address and port are explicit user inputs.
- The Server WaterWall listener bind address and transport port are also explicit user inputs. Neither endpoint is forced to `127.0.0.1`, `0.0.0.0`, or any particular numeric port.
- The public Client entry port and final service destination port are separate fields and may intentionally be equal. The inter-Core WaterWall transport port remains independent.
- All address and port inputs start blank in the panel. Listener ports must be 1024-65535 for the restricted service account; the final TCP service port may be 1-65535.
- Both listener bind fields accept explicit IP literals, including wildcard (`0.0.0.0` / `::`), loopback, and specific local interface addresses. Wildcard addresses remain invalid as connector destinations; the final service address must be a concrete reachable IP/hostname.
- Canonical partner-package validation regenerates the pair with both selected listener bind addresses, preventing import from silently reverting to defaults.
- Unit tests cover independently selected bind addresses, matching public-entry/final-service ports, partner import validation, and the Core roundtrip fixtures.

CI evidence:
- PR workflow [50139808924](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50139808924) passed backend tests, frontend build, and installer smoke.
- The second PR run [50139832802](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50139832802) also passed all three jobs.
- The post-merge run [50140263752](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50140263752) also passed all three jobs.

Privacy and deployment boundaries:
- Repository fixtures and docs use reserved documentation values or placeholders only. Never copy a user's live IP, hostname, port, panel path, username, credential or raw config into source, tests, screenshots, logs or docs.
- PR #4 itself changed the repository only; existing VPS installations require the separate in-place updater documented below. No VPS, Core process, firewall, or host network was changed by the repository merge.


## Implemented update — Safe in-place panel updater

The in-place application updater is implemented on this branch:
- Script: `scripts/update.sh`
- Intended command after merge: `curl -fsSL https://raw.githubusercontent.com/hatinati2/WaterWall-Manager2/main/scripts/update.sh | sudo bash`
- Each server is updated independently. The initial `scripts/install.sh` must not be rerun over an existing installation.
- The updater validates the expected Ubuntu installation layout, restricted service account, systemd service wiring, and private settings file. It downloads the requested repository branch, prepares the new source and frontend, then builds a replacement Python virtual environment directly at its final absolute path (venv shebangs are path-specific).
- The old application source and Python environment are retained temporarily until the new panel restarts and passes a loopback health check. Failure restores the old source/environment and attempts to restart the previous panel.
- It preserves `/etc/waterwall-manager2/manager.env`, administrator credentials/hash, selected HTTP port, private URL path, session signing secret, systemd unit files, installed Core binary/manifest, and `/var/lib/waterwall-manager2` runtime files.
- If the panel was active, only the panel service is restarted. If it was inactive, it remains stopped. The Core service is not stopped or restarted. The updater does not change firewall rules, routes, sysctl, interfaces, or other host networking.
- The panel's in-memory Diagnostics buffer is cleared when the panel process restarts. No user passwords, live IPs, hostnames, panel paths, or actual service port values belong in the repository or update logs.
- The installer smoke test invokes the updater after installing the application, verifies the panel's existing signed session remains valid, and compares hashes of private settings, Core binary/manifest, Core runtime files, and systemd service definitions before and after the update.
- This remains disposable-runner CI evidence, not proof that the owner's two VPS updates have run successfully. The owner performs the update command separately on each VPS; no remote action is performed by the assistant.

# PART A — THE MOST IMPORTANT PRODUCT REQUIREMENT

## A1. The owner does not want another professional-only panel

The owner created WaterWall-Manager (Manager 1) with the assistant, based on the official WaterWall Core and official WaterWall documentation.

Manager 1 became a large and capable technical project. It includes a 96-node documented catalog, graph editing, JSON/configuration handling, protocol-specific builders, Client/Server pairing validation, Agent pairing and two-host deployment mechanisms.

The owner has now given explicit product feedback:

- Manager 1 is too difficult to use.
- A user needs to be highly professional to understand what the current interface is asking them to do.
- The owner wants something genuinely easy and simple for ordinary people.

This feedback is the highest-priority product requirement. Do not treat it as a minor visual redesign request.

**Manager 1 is the technical reference. It is not the user-experience blueprint for Manager 2.**

Manager 2 must not recreate Manager 1's complexity with a different logo, reorganized menus, or a more attractive Node editor. It must fundamentally change how users approach tunnel creation.

## A2. The intended experience

The user should not need to know what WaterWall is internally.

The user should be able to say what they want to accomplish. The Manager should choose or recommend a suitable method, ask only for essential information, generate both endpoint configurations and explain the result.

The desired promise is:

> The user describes the result they need. The Manager chooses and builds a valid WaterWall tunnel for them.

A first screen should ask something like:

**“What do you want to do?”**

Possible user-oriented goals include:
- Forward a service from one server to another.
- Use another server as an Internet exit through a proxy.
- Connect two private networks.
- Carry UDP traffic.
- Establish a connection using a reverse connection direction.
- Build another supported specialized tunnel.
- “I do not know. Recommend the best method for my goal.”

These are user goals, not WaterWall Node names. Do not show all protocol families immediately. First understand the user's goal and then show only a small number of suitable choices.

A recommended normal user journey:

1. **Choose the goal.** Use plain language and simple illustrations or examples where useful.
2. **Identify the two endpoints.** Use neutral names such as Server A and Server B. Do not hard-code countries, providers or geographic roles.
3. **Recommend a method.** Explain in one or two simple sentences what the method does and what the user needs.
4. **Ask for essential information only.** Typically server address, listen port, final destination address/port and only those protocol-specific values that cannot safely be generated.
5. **Generate both sides.** The Client and Server configurations must be generated together from one recipe and must match.
6. **Validate automatically.** Run technical checks internally. Present actionable, human-readable messages rather than raw stack traces or unexplained WaterWall errors.
7. **Show the result.** Clearly identify which configuration belongs on which server and what the next step is.
8. **Add simple server connection/deployment later.** The initial build may generate/download reviewed configs; safe automated deployment is a later release gate.

Normal users should not need to:
- select WaterWall Node types;
- understand graph edges or the next property;
- know which Client and Server node types are counterparts;
- create a graph manually;
- read or edit JSON;
- understand Stream/Datagram/Packet layer constraints;
- manually generate or compare cryptographic key material unless unavoidable;
- copy long configuration blocks between terminals;
- execute a list of shell commands to finish an ordinary supported workflow.

**Complexity belongs inside the engine, not in the user's face.**

## A3. Product language policy — owner decision (2026-12-17)

The owner explicitly requires that **no Persian text appear anywhere in the installed software or product panel**.

This applies to:
- Panel navigation, labels, buttons, dialogs, tooltips and onboarding.
- Installer and uninstall/upgrade interfaces.
- API-returned user-visible messages, validation errors and notifications.
- Logs, event messages, support reports and generated UI text.
- Default config explanations and any text shown inside the application.

All these surfaces use English and an LTR layout. Do not add a language selector or Persian localization to the product unless the owner explicitly changes this decision.

Persian is used in the separate GitHub documentation area under `docs/fa/`. The root README links to that documentation. Every Manager 2 Recipe that becomes available must have a Persian installation/operation guide covering requirements, configuration, deployment steps, tests, troubleshooting and limitations. Do not publish a guide as ready for a model that is not implemented and tested; mark planned models clearly.

## A4. One-step panel + Core installation — owner decision (2026-12-17)

The owner expects Manager 2 to be easy for ordinary users. Requiring a separate manual WaterWall Core installation is unacceptable friction. On supported Linux architectures, the normal Manager 2 installer must install the panel and the official Core together, verify the release checksum and executable version, and show Core status in the authenticated UI. Do not send users to a separate Core installation guide during normal setup.

The first integrated release pins official Core v1.6.4 and its published checksum for Linux x64 and ARM64. A separate manual Core guide remains only as a recovery/advanced reference. Installing Core does not silently open firewall ports or change routes/sysctl/interfaces. The current Manager 2 panel now applies an allowlisted Recipe to the explicitly selected local endpoint, starts its managed Core service, exports a validated partner package, imports it on the other Manager 2 installation, and provides local Start/Stop/Restart controls. A privileged UID-checked Unix-socket broker accepts only those fixed service actions; the panel itself has no sudo permission.

## A5. Mandatory panel URL and deployment contract — owner decision (2026-12-17)

The installed panel must always use the direct-IP HTTP URL shape:

```text
http://SERVER_IP:PORT/PRIVATE_PATH/
```

This is non-negotiable. Do not require a domain name, DNS record, reverse proxy, or HTTPS URL for the panel to be reachable. Ask the installer/operator to enter the desired TCP port in 1024-65535; check that exact port for availability and ask again if it is occupied or unavailable—never auto-select a replacement. Generate the random private path (32-100 URL-safe characters) separately. The path is sensitive and must not appear in ordinary HTTP access logs.

The panel must be served directly by the Manager 2 HTTP service below that path. Static assets, API endpoints, login, downloads and SPA routes must all share the same prefix; paths outside the prefix return not found. The frontend build must use relative assets so the random path is generated at install time without rebuilding the UI.

Provision one administrator account during installation. Store only a strong password hash, a high-entropy Session signing secret, and the random path in a root-owned private environment file. Use HttpOnly/SameSite session cookies and CSRF validation for state-changing API requests. Disable Uvicorn access logging so the private URL path is not recorded.

**HTTP limitation:** HTTP does not encrypt passwords or Session cookies in transit. The random path is not encryption. The installer must clearly disclose this and must not silently open firewall rules. Documentation must tell operators to restrict the panel TCP port to trusted source IPs or use a private VPN/management network. Never claim transport confidentiality.

The product UI and installer remain English-only. Persian instructions for the URL format, installation, and operations live under `docs/fa/`.

## A6. Simple must not mean unsafe or technically dishonest

A simple UI must never:
- invent unsupported or invalid WaterWall topologies;
- hide a material security warning;
- silently change the firewall, routes, NAT, sysctl, network interfaces or forwarding;
- adopt or take over an unmanaged WaterWall installation;
- expose a generic root shell or arbitrary command API;
- deploy a live tunnel without ownership checks, backups and clear authorization;
- claim success because JSON passed a schema check;
- say a tunnel works without real protocol/application evidence.

Simplicity and correctness are both mandatory.

---

# PART B — PROJECT IDENTITY AND AUTHORITATIVE SOURCES

## B1. Official WaterWall Core

Repository: https://github.com/radkesvat/WaterWall

This is the actual networking runtime. It is authoritative for implementation behavior, compile-time Node availability and runtime semantics.

Manager 2 is a Manager/configuration product. It is not a replacement for the official Core and must not invent its own WaterWall semantics.

## B2. Official WaterWall documentation

Website: https://radkesvat.github.io/WaterWall-Docs/
Repository: https://github.com/radkesvat/WaterWall-Docs

This is the authoritative public configuration reference for Node names, settings, defaults, examples, protocol models, required placement, and documented topologies.

When uncertain, inspect both the current official documentation and the corresponding official Core implementation. If they conflict, record the discrepancy and do not guess.

## B3. WaterWall-Manager (Manager 1)

Repository: https://github.com/hatinati2/WaterWall-Manager

This is the previous, collaboratively developed project. It has extensive code and documentation and is the first place to look for proven implementation knowledge.

Manager 1 is a **reference library of engineering work**, not a template for the Manager 2 interface.

Use it to study:
- working/proven topology builders;
- protocol-specific Client/Server generators;
- schema, graph, layer and pair validation;
- config compilation and normalization;
- exact-build capability checks;
- source-pinned Node definitions and examples;
- safe secret handling;
- transfer and pairing designs;
- staged deployment, backup and rollback patterns;
- tests, failure cases and documented limitations.

Do not copy the full Manager 1 application or expose all its technical concepts to Manager 2 users. Extract only the logic that is useful to the simple goal-driven experience. Prefer small adapters and reusable pure functions over a hard runtime dependency on Manager 1.

## B4. WaterWall-Manager2 (Manager 2)

Repository: https://github.com/hatinati2/WaterWall-Manager2

This is the new product. Its differentiator is a beginner-first and intent-first workflow, backed by an internal modular Recipe Engine.

Do not confuse it with IranStock-Watcher or any other unrelated repository. IranStock-Watcher is a separate application and is not part of this WaterWall project.

---

# PART C — PRODUCT ARCHITECTURE

## C1. Core concept: user intent → verified recipe → two endpoint configs

The normal request should be represented using product concepts:

- Goal
- Endpoint details
- Recommended method
- Recipe
- Required inputs
- Generated Client configuration
- Generated Server configuration
- Validation report
- Next action

The normal user-facing domain must not be Node/Graph/JSON-first.

## C2. Intent resolver

The intent resolver maps a user's selected goal and known endpoint constraints to a small set of approved recipes.

This mapping must be deterministic and reviewable. Do not use an unconstrained language-model guess at runtime to invent a graph or choose arbitrary Nodes.

For example, the goal “forward one TCP service” may map to a small group of recipes that have been verified to achieve that result. If one method is the safe/default recommendation, recommend it instead of forcing the user to learn a protocol comparison table.

The resolver should consider:
- selected goal;
- endpoint roles and reachability direction;
- available/known Core capabilities;
- required transport;
- recipe support and known limitations;
- minimum user input burden.

If no known-valid recipe fits, explain that the requested combination is not currently supported. Never construct an unverified combination just to satisfy the request.

## C3. Modular Recipe Engine

Every supported tunnel method is a first-party, versioned Recipe.

A Recipe is a complete, known-valid tunnel design—not an arbitrary free combination of Nodes.

Each Recipe definition should include:
- stable ID and Recipe version;
- plain-language title and description;
- supported user goal(s);
- when to recommend / when not to recommend;
- endpoint roles and connection direction;
- official documentation links and source commit references;
- tested WaterWall Core version/build/artifact compatibility;
- required and optional user inputs;
- user-facing labels, explanations and validation messages;
- safe defaults;
- Client-side graph/config generator;
- Server-side graph/config generator;
- explicit counterpart mappings;
- required shared values and equality constraints;
- topology/adjacency/layer restrictions;
- secret generation and redaction rules;
- local, schema, graph and pair validation;
- warnings and limitations;
- expected result artifacts;
- automated tests and golden fixtures;
- deployment metadata only when deployment is implemented and approved.

A Recipe must generate the two endpoints together. Users must not manually coordinate Client/Server nodes or matching secrets.

## C4. Recipe registry and extension policy

Use a fixed, allowlisted registry of trusted first-party Recipe modules.

User input must never select a Python/JavaScript module, arbitrary import path, file path, shell command or code payload.

The first version does not need:
- a third-party plugin marketplace;
- arbitrary runtime plugin loading;
- user-authored code modules;
- a generic visual graph composer;
- a universal engine for every theoretically possible Node combination.

Add new recipes by adding a reviewed module, exact source evidence and tests. A small, explicit architecture is preferable to a huge generic framework.

## C5. Validation pipeline

Keep these validation/evidence stages separate:

1. **Input validation:** required fields, IP/hostname, port, ranges and user selections.
2. **Recipe validation:** the inputs are sufficient and internally coherent for this specific recipe.
3. **Schema validation:** generated Node settings conform to the pinned documentation schemas.
4. **Graph validation:** references, edges, branches, cycles, chain heads/ends and layer compatibility.
5. **Pair validation:** Client/Server counterparts, shared values, ports and protocol-specific requirements match.
6. **Exact Core capability:** the exact installed Core artifact is known to include the required Node types.
7. **Configuration acceptance:** the exact Core binary accepts the generated configuration.
8. **Service startup:** the intended Manager-owned service starts.
9. **Protocol/application acceptance:** a real handshake and controlled application payload work.
10. **Health, rollback and performance:** separately measured and evidenced.

A lower-level result never proves a higher-level result. In particular:
- Schema valid ≠ graph valid.
- Graph valid ≠ Client/Server pair valid.
- Pair valid ≠ installed Core supports every Node.
- Capability known ≠ configuration accepted.
- Service started ≠ protocol handshake works.
- TCP listener reachable ≠ application traffic works.
- CI passed ≠ production readiness.

## C6. Suggested internal component boundaries

A small implementation may use these boundaries:

- **Wizard UI:** beginner-facing screens and plain-language prompts.
- **Goal catalog:** user goals and descriptions.
- **Intent resolver:** deterministic filtering/recommendation.
- **Recipe registry:** fixed trusted modules.
- **Recipe contract:** typed input and output definitions.
- **Recipe generators:** deterministic Client and Server config generation.
- **Validation adapter:** calls proven validators in Manager 1-derived code or an independently implemented Manager 2 validator.
- **Core compatibility service:** exact artifact/build profile checks.
- **Secret service:** secure random generation, in-memory handling, redaction and no accidental logging.
- **Artifact/result service:** safe download/export and human-readable summaries.
- **Later deployment service:** narrow authenticated operations only, with exact ownership and rollback.

Do not implement every component as a microservice. These are logical boundaries and can live in one small application initially.

## C7. Technology direction

Manager 1 uses:
- Python / FastAPI backend;
- React + TypeScript + Vite frontend;
- JSON inventory and JSON Schemas;
- GitHub Actions for CI.

This stack is a reasonable starting choice for Manager 2 because it enables reuse of team knowledge and potentially tested logic. However, inspect the current Manager 2 branch before choosing or adding frameworks. Do not blindly copy dependencies or the entire Manager 1 structure.

Start with a small vertical slice. Do not spend weeks building a generic framework before one complete Recipe works from UI input through generated paired configs and validation.

---

# PART D — MANAGER 1 TECHNICAL REFERENCE

## D1. What Manager 1 already contains

Observed in the Manager 1 main branch during this conversation:

### Backend
- FastAPI application and authentication;
- catalog and schema services;
- Node and core-settings references;
- graph, layer and pair validators;
- generic two-endpoint compiler;
- topology and modular tunnel builders;
- tunnel bundle and template generation;
- multi-tunnel generation and storage;
- Manager-owned Core lifecycle and restricted local privileged helper;
- Agent pairing, identity, transport and deployment coordination;
- backups, diagnostics, metrics and operations history.

Relevant paths include:
- backend/waterwall_manager/main.py
- backend/waterwall_manager/catalog_service.py
- backend/waterwall_manager/node_schema_service.py
- backend/waterwall_manager/graph_validator.py
- backend/waterwall_manager/layer_validator.py
- backend/waterwall_manager/pair_validator.py
- backend/waterwall_manager/config_compiler.py
- backend/waterwall_manager/topology_builder.py
- backend/waterwall_manager/modular_builder.py
- backend/waterwall_manager/tunnel_bundle.py
- backend/waterwall_manager/client_template_bundle.py
- backend/waterwall_manager/advanced_tunnel_bundle.py
- backend/waterwall_manager/multi_tunnel_generation.py
- backend/waterwall_manager/tunnel_store.py
- backend/waterwall_manager/core_lifecycle.py
- backend/waterwall_manager/agent_pairing.py
- backend/waterwall_manager/agent_pairing_exchange.py

These paths are a starting map, not an instruction to copy them all.

### Frontend
Manager 1 uses React + TypeScript + Vite. Its frontend contains large builder components such as:
- frontend/src/App.tsx
- frontend/src/ModularTunnelBuilder.tsx
- frontend/src/AdvancedGraphEditor.tsx
- frontend/src/ReverseTunnelBuilder.tsx
- frontend/src/HalfDuplexTunnelBuilder.tsx
- frontend/src/WireGuardTunnelBuilder.tsx
- frontend/src/WireGuardConnectionModeBuilder.tsx
- frontend/src/MultiPathTunnelBuilder.tsx
- frontend/src/VlessTunnelBuilder.tsx
- frontend/src/VmessTunnelBuilder.tsx
- frontend/src/TrojanTunnelBuilder.tsx

Study the relevant code and tests, but do not replicate its interaction density in Manager 2.

## D2. Catalog and schemas

Manager 1 contains:
- a 96-entry public configurable Node inventory;
- 96 extracted per-Node JSON Schemas;
- core.json settings schema/reference;
- pinned provenance records;
- a catalog workbench;
- semantic graph/layer/pair checks.

The observed documentation source pin was WaterWall-Docs commit:
1ce8d08171ffc73bb22db2988fb151a757b80e53

The observed Core implementation source pin for the schema set was:
9ed31cd11554fdef73b4198413da3baebc951a83

A separate Core Settings implementation baseline in the provenance file was:
560377f5f07d4617e86f84649c04755edcd9f031

Do not treat these historical pins as current upstream HEADs. Inspect the live official repositories and update pins only through an explicit upstream-parity review.

A documented schema does not prove a specific binary contains that Node.

## D3. Existing guided examples and builders

Manager 1 includes guided templates/builders for several specific families, including:
- TCP service forwarding and encrypted TCP;
- linear stream modules such as Encryption, Header, Mux, Obfuscator, TLS and Reality;
- local SOCKS5 and HTTP proxy;
- VLESS over TLS;
- VMess over TLS;
- Trojan over TLS;
- VMess over WebSocket + TLS;
- QUIC;
- KCP;
- UDP-over-TCP;
- ENet;
- GNS;
- RTMP/RTMPS;
- TCP Reverse;
- ConnectionStripe multi-path;
- Half-Duplex TCP over TLS;
- WireGuard static-peer packet mode;
- WireGuard account-backed connection mode;
- packet-to-connection gateway / Router.

Each is topology-specific. Do not infer arbitrary compatibility between them, or across arbitrary Core versions.

A useful reference for the overall beginner flow in Manager 1 is docs/BEGINNER-TUNNEL-WIZARD.md. It is not the requirement to copy its exact interface.

## D4. Two-host mechanisms in Manager 1

Manager 1 contains a fairly advanced architecture:
- per-server Manager installations;
- Manager and Agent identities;
- Ed25519 identity;
- a one-time invitation flow;
- Noise-based PSK bootstrap exchange;
- TLS 1.3 mutual authentication for normal Agent operations;
- identity/role binding and replay protection;
- saved design library;
- multi-tunnel Prepare/Commit/Verify/Server-first Activate/Health/Rollback coordination.

This is technically useful, but a novice must not be forced to understand certificates, PSKs, Agents, manifests or distributed transactions. If reused, put the complexity behind a short, trustworthy onboarding flow.

## D5. Manager 1 limitations and product lessons

- The application has accumulated many technical features and screens.
- Users can face terminology, choices and workflows that assume networking expertise.
- The project roadmap explicitly says that the intended novice experience should be easier, but the owner now says the overall use of Manager 1 remains too difficult.
- Therefore, the Manager 2 product must begin at the user-intent layer and hide the graph model.
- Do not use “more wizards” as a synonym for simple UX; one wizard with dozens of technical fields is still too hard.
- User tests should identify whether a person can finish without understanding the underlying protocols.

---

# PART E — MANAGER 2 CURRENT REPOSITORY STATE

## E1. Confirmed repository identity and permissions

Repository: https://github.com/hatinati2/WaterWall-Manager2  
Default branch: main  
Owner: hatinati2

During the latest authenticated repository check, GitHub returned:
- admin: true
- maintain: true
- pull: true
- push: true

The GitHub integration was operational. It allowed repository metadata reads, file reads, and actual file creation.

If these tools are missing in a future conversation, report the exact access failure immediately. Do not ask for a personal access token or password in chat.

## E2. Actual commits and files

The repository was initially empty. The first documentation commits were successfully created on main:

1. Commit 3a6066950f97679ef271dfc7fcea93abf7761348
   - Created README.md.
   - Commit message: docs: establish WaterWall Manager 2 product direction

2. Commit 814752769f9cbce81b3d74906998de3d9ab04e63
   - Created docs/PRODUCT-VISION-AND-HANDOFF.md.
   - Commit message: docs: add product vision roadmap and master handoff

The branch main was read back from GitHub and its HEAD was confirmed as:
814752769f9cbce81b3d74906998de3d9ab04e63

The following two files were read back successfully from GitHub:
- README.md
- docs/PRODUCT-VISION-AND-HANDOFF.md

This paragraph records the initial repository snapshot before implementation work began. It is historical and is superseded by the latest verified implementation snapshot at the top of this document: the Manager 2 backend, frontend, Recipe Engine, API, tests, installer and documentation are now committed to `main`.

Do not use the historical statement above as the current repository status.

A GitHub repository metadata response still reported size 0 even after the two file commits, but the branch ref and recursive Git tree returned both actual files and their blob SHAs. Treat the confirmed branch ref and tree as evidence of the files existing. If investigating repository status later, re-read the branch and tree.

## E3. Previous local-only prototype — do not mistake it for committed code

A previous assistant response reported preparing a ZIP/Patch prototype with:
- Recipe Registry;
- example recipes tcp.forward and tcp.encrypted;
- FastAPI listing/detail/build endpoints;
- an adapter boundary for Manager 1 validation;
- 15 reported local tests;
- deployment intentionally disabled.

That prototype was not committed to Manager 2. Its source was not re-audited in the current repository and it may not reflect the now-clarified intent-first UI.

Do not treat it as the canonical implementation and do not claim those tests are part of the Manager 2 GitHub repository. If its archive/source is available in a future conversation, inspect it before reusing anything.

## E4. Current documentation map

- README.md — product direction and source references.
- docs/PRODUCT-VISION-AND-HANDOFF.md — original detailed product vision and implementation roadmap.
- docs/MASTER-HANDOFF.md — this full continuation and status document.

Keep the documents consistent when the product or implementation state changes.

---

# PART F — PRODUCT ROADMAP AND IMPLEMENTATION ORDER

The roadmap should optimize for a genuinely simple first user journey, not maximum feature count.

## Phase 0 — Agree on the first simple user journey

Goals:
- identify the first common user task;
- define the first screen and language;
- map the user's words to the actual tunnel outcome;
- decide what the user must enter and what the system can generate;
- identify confusing concepts and remove them from the normal UI.

Deliverables:
- a concise user-flow spec;
- screen sketches/wireframes or a working basic UI prototype;
- plain-language labels and microcopy;
- a list of minimum required inputs;
- a clear MVP boundary.

Exit criteria:
- the owner agrees that the first screen is understandable to a non-expert.

Do not ask the owner to choose among dozens of Nodes or all WaterWall protocols at this stage.

## Phase 1 — Audit one reference implementation and choose the MVP recipe

Start by inspecting the Manager 1 TCP service forwarding/encrypted TCP paths, their tests and official WaterWall examples. Verify exact topology, Node order, settings, counterpart mappings, destination semantics and transport assumptions against the current official Core and docs.

Choose the first recipe only after this audit. Reasonable candidates include simple TCP service forwarding and encrypted TCP forwarding; do not assume the previous prototype is correct without inspection.

Deliverables:
- source-backed Recipe specification;
- exact user inputs;
- sample/golden Client config;
- sample/golden Server config;
- explicit pair requirements;
- positive and negative test cases;
- limitations and warnings in plain language.

Exit criteria:
- one recipe can generate both configurations deterministically and pass Manager-side validation.

## Phase 2 — Minimal Recipe Engine

Implement only the minimum reusable engine required by the first recipe:
- typed Recipe metadata;
- fixed trusted registry;
- input validation;
- deterministic pair generation;
- generated shared secrets where appropriate;
- adapter to proven schema/graph/pair validation;
- normalized result and clear user-facing errors;
- golden output tests.

Do not add arbitrary module loading, a plugin marketplace, graph editing or a generic all-Node composer.

Exit criteria:
- generated Client and Server configs match the verified examples and all invalid input cases are rejected.

## Phase 3 — First complete beginner-first Wizard

Build a real user-facing flow:
- English-only and left-to-right product UI;
- goal selection;
- server information;
- only essential recipe-specific inputs;
- small recommendation card;
- simple review/result screen;
- downloads or another straightforward handoff;
- clear distinction between “configuration generated” and “tunnel activated.”

Do not show Node names, graph diagrams, raw JSON or expert configuration forms in the normal path.

Exit criteria:
- a person without WaterWall knowledge can complete the first task without reading docs or using the terminal.

## Phase 4 — Add useful recipes gradually

Add recipes according to user demand and source evidence. Candidate families include TLS, Reality, reverse connection, UDP, WireGuard, Half-Duplex and Multi-Path.

For every new recipe:
- inspect official documentation and relevant Core code;
- confirm endpoint direction and valid topology;
- document exact Node counterpart/adjacency constraints;
- identify required fields and safe defaults;
- generate both endpoint configs;
- implement recipe-specific validation;
- review secret handling;
- tie support to exact Core artifact evidence when required;
- add golden, positive, negative and boundary tests;
- explain limitations without jargon.

Do not add a recipe simply because a Node exists.

Exit criteria:
- every visible choice is a tested user outcome, not a loose collection of Nodes.

## Phase 5 — Easy two-server onboarding

The final product should avoid asking users to move complex JSON files or run shell commands manually when possible.

Evaluate:
- an easy one-time pairing flow with secure identity establishment;
- one Manager with a narrowly scoped Agent on the other server;
- two small Manager installations joined through a short invitation;
- a staged build/download-first release before automated deployment.

Manager 1's pairing and Agent mechanisms are useful references but must be simplified at the UX layer.

Exit criteria:
- the two intended endpoints can be identified and authorized through a short, comprehensible flow, without exchanging private keys or exposing arbitrary remote administration.

## Phase 6 — Safe guided deployment

Only after generation, validation and endpoint onboarding are reliable:
- exact host and Manager ownership checks;
- exact installed Core artifact/capability check;
- port and destination preflight;
- verified backup;
- staged configuration on both endpoints;
- explicit confirmation before disruptive actions;
- recipe-appropriate activation order;
- transport-appropriate health checks;
- controlled application payload test;
- exact-generation rollback on failure;
- clear treatment of uncertain outcomes.

No real production VPS operation is authorized merely by repository work. Obtain separate explicit authorization identifying the hosts and operation before modifying live hosts or traffic.

Exit criteria:
- a disposable, non-production two-host acceptance test proves configuration acceptance, Core service startup, protocol handshake, application traffic, health and rollback for the selected recipe.

## Phase 7 — Recipe library and Core compatibility maintenance

- add valuable documented recipes in small increments;
- maintain exact source provenance;
- track compatible Core builds/artifacts;
- do not inherit compatibility profiles across different binary artifacts;
- update the user-facing availability list according to actual supported capabilities;
- preserve backward compatibility after Manager 2 formats are released.

Exit criteria:
- each recipe is independently evidenced and regression-tested.

## Phase 8 — Usability, hardening and release

- test with genuinely inexperienced users;
- record successful completion rate, time, confusion, user mistakes and warning comprehension;
- test browser/mobile layouts and English LTR;
- test install, upgrade, backup, restore, recovery and uninstall;
- verify logs, API responses and diagnostics do not leak secrets;
- publish a precise support/evidence matrix.

Do not claim “three-minute setup” or production readiness until actual tests prove the claim.

---

# PART G — SECURITY, OWNERSHIP AND OPERATIONAL RULES

## G1. Repository work versus real server work

Repository permissions permit code changes and commits within the repository scope. They do not authorize any live server operation.

Never infer permission to:
- install software on a real VPS;
- change a live Core config;
- start/stop/restart a live Core service;
- deploy or activate a tunnel;
- change firewall/security groups, routes, NAT, sysctl, interfaces or forwarding;
- disrupt traffic or run a destructive test.

Obtain separate explicit permission for the exact non-production or production host and operation.

## G2. Never take over unmanaged WaterWall

Never assume that a WaterWall binary, systemd unit, config, listener, process, port or tunnel belongs to Manager 2.

Only manage resources with verified Manager ownership metadata. If ownership is uncertain, fail closed. Never adopt, stop, overwrite, remove or change unrelated WaterWall installations or third-party services.

## G3. No arbitrary remote execution

Do not introduce a generic remote shell, arbitrary command execution, arbitrary filesystem paths, generic root command API or unrestricted systemd access.

Remote operations must be typed, allowlisted, identity-bound, role-scoped, authenticated, replay-protected, bounded, audited and fail-closed.

## G4. Secrets

Never expose or commit:
- passwords;
- access tokens;
- private keys;
- WireGuard private keys or PSKs;
- Agent keys/certificates;
- pairing invitations;
- session secrets;
- secret panel URL paths;
- real customer tunnel configs.

Generate high-entropy secrets locally when appropriate. Keep private keys at their owning endpoint. Redact secrets before validation/logging where possible. Test redaction.

## G5. Security decisions for Manager 2 are not all inherited automatically

Manager 1 has specific constraints (for example one-admin-per-installation, fixed product conventions and per-server Manager model). Do not silently copy those constraints into Manager 2. Manager 2's direct-IP HTTP-only panel contract is a separate, explicit owner decision in this handoff and must remain mandatory: do not switch the panel to HTTPS or require a domain, DNS, or reverse proxy.

Review Manager 2 security requirements deliberately. However, strong authentication, secret protection, safe ownership boundaries, no arbitrary root execution and honest security claims are mandatory.

## G6. Honest evidence

Always state whether a result is:
- planned;
- designed;
- implemented;
- locally unit-tested;
- passed in GitHub Actions;
- validated against official source/docs;
- confirmed against a specific installed Core binary;
- tested on disposable non-production hosts;
- tested with real application traffic;
- tested in production (only if separately authorized).

Never describe a lower evidence tier as a higher one.

## G7. Historical Manager 1 sandbox policy

Manager 1's master handoff documents a frozen/prohibited historical Runtime Sandbox direction (including Bubblewrap, namespaces and disposable Core processes). If reusing Manager 1 components, inspect and respect its specific constraints. Do not resurrect that historical path merely to make validation appear stronger. Design any non-production operational acceptance explicitly and safely; obtain authorization before running it.

---

# PART H — COLLABORATION AND GITHUB WORKFLOW

Before every coding task:
1. Check that the GitHub operations are actually available in this conversation.
2. Read current Manager 2 repository metadata, branch head and tree.
3. Read the relevant Manager 2 code/docs.
4. Read the corresponding Manager 1 implementation and tests.
5. Check official WaterWall source/docs for every protocol-specific assumption.
6. Define a small scope and a test plan.
7. Preserve newer commits; never overwrite changes based on stale SHA values.

During work:
- make small, reviewable commits;
- test every recipe;
- inspect the diff;
- update README, roadmap and this master handoff when facts change;
- confirm commit/write responses;
- read back the final files and branch head from GitHub before claiming success.

If GitHub tools disappear or read/write operations fail:
- immediately tell the owner which capability failed (read, branch, write, PR, merge);
- stop repository modification;
- do not pretend public web access equals authenticated repository access;
- never ask for passwords or tokens in chat;
- continue with independent research/design only if useful.

The owner expects direct progress on the repository when connected. Be clear about what was committed versus merely drafted locally.

---

# PART I — NEXT ACTIONS FOR THE NEXT ASSISTANT

A future assistant receiving this file should do the following:

1. Read the latest verified implementation snapshot at the top of this document first; it supersedes older historical notes below.
2. Recheck the repository's current `main` HEAD, open PRs, and latest CI runs before changing code.
3. Preserve the non-negotiable product requirements: English-only LTR product surfaces; direct-IP HTTP at `http://SERVER_IP:PORT/PRIVATE_PATH/`; no mandatory HTTPS/domain/DNS/reverse proxy; no automatic firewall or network changes.
4. Keep Manager 2 beginner-first. Do not expose WaterWall Nodes, raw graphs, JSON, or arbitrary Node combinations in the normal user flow.
5. Inspect current Manager 2 source and the relevant Manager 1 implementation/tests before implementing a new Recipe or deployment capability.
6. Verify all protocol-specific assumptions against the exact official WaterWall Core release and official documentation. Never infer Core capabilities or privileges from a different build.
7. Keep Core privilege requirements recipe-specific. Do not run every Core process as root; grant only the narrow capabilities actually required by an audited Recipe.
8. Maintain the evidence boundary between configuration generation, validation, exact binary acceptance, systemd startup, handshake, real application traffic, health, rollback and production qualification.
9. The next major acceptance milestone is a disposable two-host test across independent machines and a controlled network. The current two-panel CI test is loopback-only and Panel B uses a test-only process controller; it is not a two-VPS test.
10. Do not install software, deploy a tunnel, stop services or change firewall/network settings on a real VPS without separate authorization naming the exact host and operation.
11. Make small commits, run the complete CI workflow, inspect diffs, and read back changed files and branch heads from GitHub before claiming completion.

The owner should not have to explain again that Manager 1 is too complicated, that the panel must be HTTP, or that product UI must be English-only. These decisions are already established.

---

# PART J — FINAL PRODUCT DEFINITION

WaterWall Manager 2 is not “WaterWall Manager 1 with a modular codebase”.

It is a new, simpler product experience that puts ordinary users first.

Internally it may use strict, versioned, modular Recipes and sophisticated validators. Externally it should feel like a guided assistant:

- “Tell me what you need.”
- “Here is the method I recommend.”
- “Enter these few details.”
- “I have built both sides and checked that they match.”
- “Here is what happens next.”

The product must hide complexity without hiding risk, and automate correctness without making unsupported claims.

**If a non-expert still has to understand WaterWall Nodes, graph topology, JSON, or Client/Server pairing to use the normal path, Manager 2 has failed its primary goal.**


---

## Modular Recipe Engine — development branch update (2026-12-18)

A follow-up modularization change is being prepared on branch `feat/modular-recipe-engine-mux`, based on current `main` commit `ce722d4f3aa5909b20db4ffdd32adbacfe13b994`. Keep it in a Draft PR until backend tests, frontend build, installer smoke, and the real pinned-Core Mux payload roundtrip all pass.

### Implemented in this branch

- Added `waterwall_manager2.modules.registry` as a static allowlist and module composition engine. It exposes safe catalog metadata, rejects unknown/pending modules and duplicate/unmatched stacks, and builds deterministic linear graphs.
- Paired module composition preserves Client declaration order and reverses the corresponding Server-side module order.
- Added a second recipe, `tcp.mux-encrypted-forward` v1.0.0, composed from `multiplexing.mux` and `security.encryption`.
  - Client topology: `TcpListener -> MuxClient -> EncryptionClient -> TcpConnector`.
  - Server topology: `TcpListener -> EncryptionServer -> MuxServer -> TcpConnector`.
  - Mux uses the official documented timer-based parent selection (with its required duration) and matching Reactive flow control.
  - The existing `tcp.encrypted-forward` v1.1.0 Recipe and package format remain accepted.
- Added authenticated `GET /api/modules` and generalized the Recipe build route to allow only static registry IDs.
- The Core API accepts an explicit allowlisted `recipe_id`; peer packages include the matching recipe ID/version and are validated by regenerating the exact endpoint pair through that recipe.
- Core runtime status now recognizes any registered Recipe/version instead of hard-coding the original TCP recipe.
- The panel exposes the Mux selection and a module catalog. TLS and Half-Duplex are accurately marked `integration_pending`, not selectable/ready.
  - TLS remains pending secure certificate/private-key provisioning and handling in both local runtime and partner packages. Do not disable TLS certificate verification as a shortcut.
  - Half-Duplex remains pending a tested pair of independent directional carrier paths and the server-side pair references.
- Added backend tests for composition order, pending/unknown module rejection, Mux pair regeneration, endpoint tampering, recipe catalog and Mux peer import.
- The installer smoke test's isolated Core roundtrip now selects `tcp.mux-encrypted-forward`; the separate two-Manager integration continues testing the original Recipe for backward compatibility.
- Added Persian Mux guide `docs/fa/models/tcp-mux-encrypted-forwarding.md` and linked it from the Persian guide index and installation documentation.

### Exact pinned Core compatibility

The Manager 2 installer uses official WaterWall Core v1.6.4. The annotated `v1.6.4` tag resolves to source commit:

```text
4f9b32653b1aaa7630e86bcb542a2c06dc71e4a4
```

The tree at that exact release commit contains `MuxClient`, `MuxServer`, `EncryptionClient`, `EncryptionServer`, and the official Mux test cases. The new Mux Recipe records this exact release commit rather than a later `main` commit.

### Validation status and operational boundaries

- Unit/API tests and CI are added but must not be described as passing until the new Draft PR workflow reports success.
- The installer smoke test is designed to run the two-Core Mux + Encryption payload roundtrip on loopback with the pinned v1.6.4 binary. This is not a two-VPS/public-WAN test.
- The old encrypted TCP recipe remains the default selection unless an operator explicitly chooses Mux.
- No live VPS, firewall, NAT, routes, sysctl, interfaces, Core service, or network state was changed while preparing this branch.
- The user has confirmed that they independently ran the previously supplied application updater successfully on both VPSs. No new updater command is needed until this PR is merged and the user asks/chooses to update those installations.


---

## Current tunnel management — development branch update (2026-12-18)

A follow-up feature is being prepared on branch `feat/manage-current-tunnel`, based on current `main` commit `24c1ed9be4acae53af1dce7af06fda237c4d76a4`. Keep it in a Draft PR until backend tests, frontend build, installer smoke, and all current-tunnel management tests pass.

### Intended and implemented scope

- Adds authenticated `GET /api/core/managed-tunnel` to return safe, editable endpoint fields for the locally applied allowlisted Recipe. The response is regenerated from the validated partner package and checked against the exact local `tunnel.json`. It never returns shared secrets or raw Core JSON.
- Adds `POST /api/core/delete` as a fixed-scope operation with no user-supplied paths or shell commands.
- Deletion stops/disables the managed Core systemd unit through the existing fixed-action Unix-socket broker, waits for it to become inactive, then removes only `tunnel.json`, `core.json`, `peer.json`, and `runtime-state.json`.
- The runtime snapshots these files first. If stopping or removing fails, it restores the prior files and attempts to restore the previous service state. Logs, libs, Core binary/manifest, systemd unit, Manager 2 panel settings, and host networking are not removed or modified.
- The UI adds a **Current tunnel** section with local role, Recipe, endpoint addresses/ports and applied time; **Edit configuration** preloads those values into the existing Wizard; saving changes generates a fresh partner package and reminds the operator to import it on the other server.
- **Remove tunnel from this server** requires explicit in-panel confirmation and explains that the partner endpoint on the other server is not deleted. The operator must repeat the deletion on the other Manager 2 installation.
- The current product stores one local Recipe per Manager 2 installation. This feature manages that current local configuration; it is not a multi-tunnel list or concurrent multi-tunnel runtime.
- Added backend tests for secret-free config retrieval, local-only deletion, preserving logs/libs, stop failure rollback, and API error/success paths. Added Persian operating instructions.

### Validation and boundaries

- CI must pass before this branch is marked ready or merged.
- Existing live installations are not changed by the feature branch or CI.
- The delete operation is strictly scoped to the four Manager 2 runtime files and the existing Manager 2 Core unit action.


---

## Two-host acceptance preparation — 2026-12-18

- README installation/update instructions were merged by PR #10 at commit 8d7b187f34b5bf8fb4ef1f46360a6ddf993d127f.
- The next acceptance milestone is validation on two separate disposable hosts across a controlled, routable network. Existing CI tests run on one GitHub Actions runner and use loopback; they must not be described as a two-host test.
- The two-host acceptance kit is being added as a bounded TCP echo/probe helper plus English and Persian operator runbooks. The echo service binds only to an explicitly selected loopback address. Probe destination address, destination port, connection count and payload size are explicit operator inputs. The helper does not edit firewall rules, routes, services or Core configurations.
- The runbook's result is not claimed until an operator actually runs it on two independent disposable hosts and records non-secret evidence. The owner's existing VPS installations are not test targets without separate explicit authorization.
- Keep the manual Partner package transfer/import flow as the tested procedure. This work does not introduce Agent pairing, automatic remote deployment, firewall management, multi-tunnel support, or any production qualification.


---

## Secure server-pairing foundation — 2026-12-18

PR in progress: feat/secure-server-pairing-foundation.

- Introduces a stable local Manager UUID and Ed25519 signing identity stored in a private pairing subdirectory beneath the existing Manager 2 state directory.
- Adds signed WWM2 invitations bound to the inviter's existing direct-HTTP panel port/private path, advertised address and remote endpoint role.
- Invitation lifetime is bounded (30-600 seconds; default five minutes). The invitation code is a temporary bearer secret and must be transferred privately.
- Derives an invitation-specific 32-byte PSK with HKDF-SHA256. The private key remains on its owning Manager. The local SQLite registry stores the invitation token hash and derived PSK, not the token in plaintext.
- Invitation consumption is an atomic SQLite transaction; concurrent consumers cannot both consume the same invitation.
- This is only a local cryptographic/persistence foundation. It is not exposed in the normal panel UI and does not create a WebSocket listener, pair two live panels, grant remote deployment permission, deploy a tunnel, or change firewall/network/systemd state.
- Next increment: implement the exact invitation-bound Noise exchange over a WebSocket route beneath the existing random panel path and current user-selected panel port; then persist the remote public identity/peer profile. The exchange must not add another fixed port or automatically change firewall rules.
- Evidence requires unit tests for the cryptographic foundation and separate transport/integration tests before describing two installations as paired.


---

## Invitation-bound Noise pairing transport — 2026-12-18

PR in progress: feat/secure-pairing-noise-websocket.

- Extends the local identity foundation with a bounded pairing_peers registry containing only peer public keys, fingerprints, complementary endpoint roles, pairing time and invitation ID.
- Uses the existing direct-IP panel HTTP port and random private path for a single WebSocket route. No additional listener or fixed port is introduced.
- The WebSocket route accepts only the wwm-noise-v1 subprotocol and WWM2 invitation preface, then one Noise_NNpsk0_25519_ChaChaPoly_BLAKE2s session and one signed identity request. It has no Core, shell, arbitrary filesystem or network/firewall operations.
- Adds authenticated HTTP endpoints for invitation creation, invitation preview, peer connection, and listing saved peer identities. The panel adds a beginner-facing Server Pairing tab with a separate-channel fingerprint confirmation.
- The inviter's public key is carried inside the signed code; the UI and docs explicitly require independently comparing the fingerprint through a trusted separate channel.
- Pairing creates no Core configs, does not import partner packages, does not start/stop Core, and does not modify firewall/network/systemd settings.
- CI tests use isolated state directories and the local WebSocket test client. They do not prove reachability between two independent Internet hosts. The two-host acceptance runbook remains the separate manual acceptance step.


---

## Two-process pairing integration coverage — 2026-12-18

- Extended scripts/tests/two-manager-roundtrip.py so the existing disposable installer smoke test now pairs the real Panel A installed service with a separate Panel B HTTP process over the WebSocket listener.
- Panel B receives a separately created, mode-0700 Manager state directory owned by the Manager service account. It does not share Panel A's identity key or peer database.
- The test creates a short-lived invitation on A, previews it on B, proves a wrong independently-entered fingerprint is rejected without connecting, performs the invitation-bound Noise exchange, verifies the reciprocal public peer records and complementary Client/Server roles, and verifies that replaying the invitation is rejected.
- The existing Core partner import and byte-exact TCP traffic tests continue afterwards. This remains a one-runner loopback integration, not two independent cloud/VPS hosts.


---

## Two-host pairing acceptance runbook — 2026-12-18

- Updated both English and Persian disposable-host acceptance guides to include the new Server Pairing UI before Core tunnel setup.
- The procedure requires Server B to reach Server A's existing panel port over a trusted network; it explicitly documents that no new listener port is added and the panel remains direct HTTP.
- The procedure requires out-of-band inviter fingerprint confirmation and private transfer of the five-minute WWM2 bearer code.
- Pairing is identity-only; the existing manual Recipe Apply/partner-package workflow is still used for Core tunnel configuration and traffic testing.
- The guide states the current no-unpair UI limitation and instructs operators to restore/destroy disposable hosts after acceptance.
- CI now proves two separate panel processes on loopback; a run on two independent disposable hosts/public network remains a distinct, not-yet-completed acceptance tier.


---

## Local paired-peer lifecycle — 2026-12-18

PR in progress: feat/forget-paired-server.

- Adds a scoped Forget action to remove a single verified public peer identity from this Manager installation only.
- The API accepts a canonical Manager UUID and deletes one row from the local pairing peer registry using a bounded SQLite transaction. It does not accept a filesystem path, remote command or arbitrary identifier format.
- The panel requires explicit confirmation and explains that the peer record on the other Manager remains until separately forgotten there.
- Forget does not stop Core, remove tunnel files, revoke remote credentials or change firewall/network/systemd state.
- Tests verify local-only removal, preservation of the other Manager's record, idempotent not-found behavior and invalid identifier rejection.



---

## Verified main snapshot — 2026-12-18 (supersedes older in-progress notes above)

**Repository:** `hatinati2/WaterWall-Manager2`  
**Verified `main` commit:** `7bc8437b838bb2d91c545952c0626d39ce074a3f`  
**Latest merged feature:** [PR #16 — local Forget control for paired servers](https://github.com/hatinati2/WaterWall-Manager2/pull/16)  
**Latest observed CI:** [workflow 50179705904](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50179705904) — backend-tests, frontend-build and installer-smoke all completed successfully.  
**Open PRs at this review:** none.

### What is merged and available on main

- PR #8 introduced the modular Recipe engine and the `tcp.mux-encrypted-forward` Recipe. The two executable tunnel Recipes are **Encrypted TCP forwarding** and **Mux + Encryption**. WaterWall Encryption and Mux are marked ready in the module catalog.
- TLS remains integration-pending until Manager 2 has secure certificate/private-key provisioning, storage, backup and partner-package handling. Half-Duplex remains integration-pending until two independent directional carrier paths and their paired references can be represented and validated. Core nodes being available does not make these Manager 2 Recipes executable.
- PR #9 added **Current tunnel** details, edit and safe local removal. A Manager 2 installation still manages only one local tunnel configuration at a time. Removal affects only the local installation; the peer tunnel must be changed or removed separately.
- PRs #12–#15 added signed one-time pairing invitations, invitation-bound Noise-protected WebSocket identity exchange over the existing panel listener, reciprocal peer identity persistence, independent fingerprint confirmation, two-process CI coverage and English/Persian acceptance documentation.
- PR #16 added **Forget on this server**. It removes only the selected remote public identity from the local peer registry. It does not notify the remote Manager, revoke credentials, stop Core, remove tunnel files, or change firewall/network/systemd state. To clear both peer records, repeat Forget in both panels. Forget is not tunnel removal.
- Partner-package transfer/import remains a separate user-mediated process. Pairing does not deploy Core configuration or grant SSH, shell, or remote service-control access.
- The panel remains direct HTTP by IP at `http://SERVER_IP:PORT/PRIVATE_PATH/`. Do not add a mandatory HTTPS/domain/DNS/reverse-proxy requirement. HTTP is plaintext; restrict access to trusted source IPs or a VPN. The installer does not open firewall ports.
- All product UI, installer, logs, notifications, validation errors and generated text remain English-only/LTR. Persian belongs only in `docs/fa/`.
- All listener bind addresses and ports remain operator-selected. Do not introduce fixed public listener ports or addresses in product behavior.

### Current evidence and its limits

- Workflow `50179705904` passed all three jobs on the PR #16 merge commit.
- CI exercises two independent Manager 2 HTTP processes and two official WaterWall Core processes on one disposable runner using loopback. It verifies invitation creation/preview, wrong fingerprint rejection, the invitation-bound Noise exchange, reciprocal peer identity persistence, replay rejection, local-only Forget (including preserving the other Manager's record), partner-package import, exact binary TCP application payload, restart/stop and sanitized Diagnostics.
- This CI is not a two-independent-VPS/public-Internet/provider-firewall acceptance test. The documented disposable two-host runbook has not yet been executed on two independent hosts. Do not claim that it has.
- The owner previously reported that the existing tunnel worked on the two live VPS installations after manually running the panel updater. This is owner-reported operational feedback, not independent remote verification and not evidence for the newer Pairing or Mux Recipe on those VPSs.
- No assistant action has deployed to either live VPS or changed firewall, NAT, routes, sysctl, interfaces or network state.

### Immediate next milestone

1. Execute the current `docs/TWO-HOST-ACCEPTANCE.md` procedure on **two separate disposable hosts** and record only non-secret evidence for standard encrypted TCP, Mux + Encryption, and Encrypted UDP forwarding. The UDP acceptance probe and both-language runbook sections are now included in the active documentation branch. Never substitute the owner's live VPSs without separate authorization naming the exact hosts and actions.
2. After recording two-host evidence, continue with another beginner-facing Recipe such as a proxy goal. Audit each selected topology against the exact pinned Core source/version, implement its matched Client/Server generator and partner-package validation, add Core payload tests, and publish its Persian guide. Do not expose a generic Node graph editor to ordinary users.
3. Multi-tunnel-per-host, Agent deployment, TLS, Half-Duplex, SOCKS5/HTTP proxy, VLESS/VMess/Trojan, WireGuard/TUN, reverse and multipath Recipes remain separate future milestones; do not imply they are present merely because related Core nodes exist.

### Documentation consistency note

Earlier sections of this file and some older README paragraphs described the modular engine, pairing or Forget as in-progress. Treat this dated snapshot plus the current source, workflow and Recipe catalog as authoritative where historical notes conflict. The documentation synchronization change also updates the two-host runbooks and Persian model index to reflect the merged state.


---

## Encrypted UDP forwarding Recipe — implementation branch update (2026-12-18)

**Branch:** `feat/encrypted-udp-forward-recipe`  
**Base:** main commit `3e6531fe741c1fd1f9366472597ae6ce05483bc1`  
**Status:** merged into `main` by [PR #19](https://github.com/hatinati2/WaterWall-Manager2/pull/19). Merge commit: `292511d678b3c8dc46a60224ee4e88bbdc68cdb3`. The final PR-head and post-merge workflows both passed backend tests, frontend build and installer smoke.

### Recipe design

- Recipe ID: `udp.encrypted-forward`, version `1.0.0`, goal `service.forward.udp`.
- Client topology: `UdpListener → EncryptionClient → UdpConnector`.
- Server topology: `UdpListener → EncryptionServer → UdpConnector`.
- Uses the ordinary datagram mode of EncryptionClient/EncryptionServer. It deliberately does not enable `packet-mode`; that is a different IPv4 packet topology.
- Source review is pinned to official WaterWall Core v1.6.4 commit `4f9b32653b1aaa7630e86bcb542a2c06dc71e4a4`. Official docs source HEAD used for node reference review: `719f346e7f0a695ff6e9236fe20bd5d5a3216ea6`.
- Listener addresses and ports remain explicit operator inputs. The restricted Manager 2 service requires listener ports in 1024–65535; the final UDP destination port is separately selected from 1–65535. No public address or service port is hardcoded in the product.
- The Recipe uses the existing reviewed WaterWall AEAD secret generation and a 16,356-byte maximum plaintext frame. Larger datagrams are dropped whole; the product does not fragment them.
- UDP delivery remains best-effort: no additional retransmission, reliable delivery, or ordering is provided. WaterWall AEAD is not TLS.
- The versioned Recipe registry and partner-package validator include the new UDP builder. Current tunnel extraction recognizes UdpListener/UdpConnector types from the Recipe transport metadata, allowing safe edit/details for UDP without exposing secrets or raw Core JSON.
- The beginner Wizard offers **Encrypted UDP forwarding** and dynamically presents the transport node names and UDP-specific delivery warnings in English only.
- Persian user guidance has been added at `docs/fa/models/udp-encrypted-forwarding.md` and linked from the Persian guides/model index.

### Test coverage added on this branch

- Backend Recipe tests cover fixed topology, exact paired settings, source metadata, operator-selected binds/ports, input rejection, secret bounds and tamper rejection.
- API tests cover UDP Apply, partner-package import, current-tunnel extraction and secret-free output.
- The installer smoke sequence now invokes `scripts/tests/udp-core-roundtrip.py` using the pinned official Core binary. It launches a temporary loopback UDP echo service and two independent official Core processes, checks empty and binary datagrams for exact roundtrip and verifies service Restart/Stop.
- All new test code runs only on disposable CI infrastructure. It does not target owner VPSs or alter firewall, routes, services, or host networking outside the isolated smoke environment.
- Final exact-head CI evidence: PR workflow run `50280952736` and post-merge main workflow `50281314552` both completed successfully; backend-tests, frontend-build and installer-smoke all passed. The installer-smoke log explicitly reports `Encrypted UDP Core roundtrip passed` for the official v1.6.4 binaries, including empty and binary datagrams, exact payload comparison and Restart/Stop. This proves the selected datagram Recipe on loopback in a disposable runner only; it is not two-VPS/public-WAN acceptance or production qualification.

