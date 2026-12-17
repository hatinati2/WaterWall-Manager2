# WaterWall Manager 2 — Product Vision, Architecture, Roadmap & Master Handoff

**Document type:** canonical continuation brief for future development conversations  
**Repository:** https://github.com/hatinati2/WaterWall-Manager2  
**Owner:** hatinati2  
**Status date:** 2026-12-17  
**Document language:** English for reliable machine interpretation. The product UI, installer, notifications, validation messages and logs must be English-only and left-to-right. Persian is reserved for separate guides under `docs/fa/`.

> **Critical instruction:** Read this whole document before coding. The most important requirement is not merely modular code. The most important requirement is that Manager 2 must be dramatically easier to use than WaterWall-Manager (Manager 1). Manager 1 is the technical reference, not the user-experience template. Do not rebuild its expert-oriented complexity under a new name.

---

## 0. Executive summary — the project in 30 seconds

The owner created WaterWall-Manager (Manager 1) together with the assistant, using the official WaterWall Core and official documentation as the technical foundation.

Manager 1 evolved into a powerful technical panel. It contains a large Node catalog, graph editor, JSON-oriented workflows, many tunnel builders, pair validation, Agent pairing, and two-host deployment machinery. The owner has explicitly clarified that using Manager 1 is too difficult for ordinary people: users need too much networking and WaterWall expertise to understand what to choose and how to configure it.

Manager 2 must solve that problem.

The desired product is a simple guided tunnel creator for non-experts:

1. Ask what the user wants to achieve, using plain language.
2. Ask only for essential information, such as the two server addresses, required ports, and the final local service or destination.
3. Recommend a suitable documented tunnel method and explain it simply.
4. Let the user choose a method when multiple suitable methods exist.
5. Automatically generate the correct, mutually compatible configuration for both endpoints.
6. Validate the pair and explain errors in ordinary language.
7. In a later phase, make the two endpoints easy to connect and deploy safely, with backup and recovery.
8. Test the actual tunnel before claiming it works.

The user must not need to understand Nodes, graph edges, the meaning of next, Client/Server node pairs, raw JSON, or low-level protocol internals to complete the normal workflow.

**Internal architecture can be sophisticated. The visible product must feel simple.**

One sentence to preserve the goal:

> The user tells the Manager what they need; the Manager chooses and builds a valid WaterWall tunnel for them.

---

## 1. Project identity and source hierarchy

There are four distinct things. Never confuse them.

### 1.1 Official WaterWall Core — runtime authority

Repository: https://github.com/radkesvat/WaterWall

This is the actual networking core. It defines what the software can execute. Manager 2 is a management and configuration product; it is not a replacement for the WaterWall runtime.

### 1.2 Official WaterWall documentation — configuration authority

Documentation: https://radkesvat.github.io/WaterWall-Docs/  
Repository: https://github.com/radkesvat/WaterWall-Docs

The official documentation defines documented Nodes, settings, defaults, examples, protocol models, valid placements and supported topologies.

When a behavior, setting, pairing rule or topology is uncertain, inspect both the official documentation and the corresponding Core source. Do not guess.

### 1.3 WaterWall-Manager — predecessor and technical reference

Repository: https://github.com/hatinati2/WaterWall-Manager

This is the previous manager that the owner and assistant developed together. It is a substantial project and contains valuable technical knowledge, code, tests, source pins, configuration examples, topology generators, validators, and operational safety mechanisms.

Manager 1 is **not** the product design to copy blindly. In particular, do not expose its large Node palette, complex graph builder, numerous technical forms, or JSON concepts as the normal beginner workflow. The owner's explicit feedback is that this version is too hard for ordinary people.

Use Manager 1 as a reference for:
- verified WaterWall topology examples;
- documented Node schemas and settings;
- graph, layer and Client/Server pair validation;
- configuration compilation and normalization;
- protocol-specific generation logic;
- exact-build capability evidence;
- secure endpoint transfer and Agent coordination ideas;
- backup, rollback, ownership and safety patterns;
- regression tests and known limitations.

Do not copy the whole application or its complexity into Manager 2. Prefer extracting small, proven, independently testable pieces and adapting their interfaces to Manager 2's much simpler product model. Avoid a hard runtime dependency on Manager 1 unless a deliberate architecture decision justifies it.

### 1.4 WaterWall-Manager2 — new product

Repository: https://github.com/hatinati2/WaterWall-Manager2

This is the new project being built. At the start of this work it was observed to be empty. This initial documentation establishes the product direction. Do not claim that a functional application exists until implementation is committed and tested.

---

## 2. Owner's clarified product requirement — highest priority

The owner said:

- “کار با اون ورژن قبلی خیلی سخته”
- “طرف باید خیلی حرفه ای باشه بفهمه”
- “من یه چیزی می خوام راحت و ساده”

Meaning: the previous version is too difficult; a user must be very professional to understand it; the owner wants something easy and simple.

This is not a minor UI preference. It is the central product requirement and must override engineering temptation to expose more controls.

### 2.1 What “simple” means in practice

A normal user should be able to:
- understand the first screen without knowing WaterWall;
- choose a goal, not a Node type;
- understand what each option does without reading technical documentation;
- provide a small number of human-readable inputs;
- accept safe defaults without tuning low-level settings;
- have the Manager generate both endpoint configurations together;
- see a meaningful success or failure explanation;
- avoid copying or editing long JSON files during the normal workflow;
- avoid running a long sequence of shell commands;
- avoid being forced into an expert editor.

A user should not need to know:
- WaterWall's internal Node names;
- how Nodes are linked using next;
- which Client and Server Nodes must match;
- the order in which low-level Nodes must be chained;
- JSON structure or schema rules;
- transport/framing layer compatibility;
- exact WaterWall version-specific details;
- cryptographic key formats, except where user participation is genuinely unavoidable.

The Manager should own that complexity.

### 2.2 Do not confuse simplicity with unsafe automation

Simplicity must not mean:
- generating technically invalid configurations;
- hiding security warnings that matter;
- making unsupported combinations appear available;
- silently changing firewall, routing, NAT, sysctl or host networking;
- taking over existing WaterWall installations;
- running arbitrary root commands;
- deploying without backups, identity checks and recovery;
- claiming a tunnel works when only static JSON validation passed.

The product must be simple for the user and conservative internally.

### 2.3 The visible experience is intent-first

The first question should resemble:

**“What do you want to do?”**

Possible user-oriented goals (these are product categories, not a promise that every category is already implemented):
- Forward a service from one server to another.
- Use the second server as an Internet exit through a proxy.
- Connect two private networks.
- Carry UDP traffic.
- Establish a connection when the usual direction is blocked or unavailable.
- Create another supported specialized tunnel.
- “I do not know — recommend a method for me.”

Do not start by asking “Which WaterWall Node do you want?” or “Which graph topology do you need?”

Once a goal is selected, show only the small set of tunnel methods known to implement that goal correctly. If one method is clearly appropriate, recommend it instead of forcing the user to study a long protocol list.

### 2.4 Suggested normal flow

A normal flow should be short and predictable:

**Step 1 — Goal**  
“What are you trying to achieve?” Use plain English (LTR) labels.

**Step 2 — Servers**  
Identify the two participating machines using neutral labels such as “Server A” and “Server B”, or user-provided names. Do not hard-code Iran/foreign, country, provider or geographic direction. Ask for addresses only when required. Explain which machine receives incoming traffic and which machine reaches the final local service.

**Step 3 — Recommended method**  
The Manager filters the Recipe library by the selected goal, server capabilities, direction and required transports. Present at most a few suitable options, with simple descriptions:
- what it does;
- what the user needs;
- any important limitation;
- why the Manager recommends it.

Do not list every Node or every possible combination.

**Step 4 — Essential settings**  
Ask only for essential information: server address, listen port, local destination address/port, and any unavoidable protocol-specific choice. Generate random credentials automatically where appropriate. Keep expert-only settings hidden and use validated defaults.

**Step 5 — Build and verify**  
Generate both matching configurations from the same Recipe input. Validate required fields, both endpoint graphs, protocol counterpart pairs, ports, Core capability and any recipe-specific constraints. Explain errors in ordinary language and identify which field needs correction.

**Step 6 — Result / next action**  
Show a simple, understandable result. In the first release this may be two reviewed/downloadable configuration files. Later it can offer a safe guided deployment once the endpoint-connection and deployment model is implemented and tested.

The design target is not a rigid number of clicks. Measure real novice usability before announcing a time target.

### 2.5 Expert controls

The normal beginner workflow must not expose an Advanced Graph Editor, Node palette, raw JSON or dozens of expert fields.

An optional expert area may be considered later, but:
- it must remain separate from the normal path;
- it must never be required to complete a supported standard recipe;
- it must not make the first screen intimidating;
- it must not be used as a shortcut for incomplete beginner functionality.

The owner may ultimately prefer no expert editor at all in Manager 2. Do not assume it is required just because Manager 1 has one.

---

## 3. Product design: separate the simple UX from the complex engine

The main design rule is:

**Simple front end → intent resolver → versioned Recipe Engine → proven validation logic → two endpoint artifacts.**

### 3.1 Intent layer

This translates the user's goal into a set of suitable recipes. It should use human concepts, not WaterWall internals.

Example internal mapping:
- goal: forward one TCP service;
- candidate recipes: only source-backed and tested topologies that provide that result;
- inputs: endpoint addresses, listening port and destination;
- result: an exact Recipe ID/version and a normalized input object.

This mapping must be explicit, reviewable and covered by tests. It must not be a language-model guess at runtime that invents arbitrary Nodes.

### 3.2 Recipe Engine

Every supported tunnel method is an independent, versioned Recipe module.

A Recipe is not an arbitrary sequence of Nodes. It is a complete, known-valid tunnel design with:
- unique ID and Recipe version;
- human-readable name and description;
- supported user goals;
- supported direction/endpoint roles;
- compatible WaterWall Core version/build range or exact artifact evidence;
- required and optional user inputs;
- field labels, explanations and validation constraints;
- safe defaults;
- Client-side graph/config generator;
- Server-side graph/config generator;
- explicit counterpart mappings;
- topology and layer constraints;
- secret generation and handling rules;
- static validation rules;
- exact-build capability requirements;
- known limitations and warnings;
- output artifact definitions;
- optional deployment plan, only when the deployment layer is authorized and supported;
- tests and official source/documentation provenance.

Each Recipe must build both endpoints together. The user should never have to manually make the Client graph match the Server graph.

### 3.3 Recipe registration

Use a registry of known first-party Recipe modules. User input must never be able to import arbitrary Python/JavaScript modules, call arbitrary code, or select a filesystem path.

Each Recipe must pass a registration contract and automated tests.

The first version does not need a third-party plugin marketplace or arbitrary external extensions. That would add complexity without helping the owner's immediate usability goal.

### 3.4 Validation layers

Keep these evidence layers separate and visible in the product's internal diagnostics:

1. Input validation: required fields, IPs, ports, ranges and user choices.
2. Recipe validation: the input set is sufficient and coherent for that Recipe.
3. Schema validation: generated settings match the documented Node schemas.
4. Graph validation: references, edges, branches, cycles, chain heads/ends and layer compatibility.
5. Pair validation: Client/Server counterpart requirements and shared parameters match.
6. Exact Core capability: the specific installed Core binary is known to include the required nodes.
7. Configuration acceptance: the exact Core build accepts the generated configuration.
8. Service startup: the intended Manager-owned service starts.
9. Protocol/application acceptance: a real handshake and controlled application payload work.
10. Health, recovery and performance: tested separately.

A result at one layer must never be described as proof of a later layer.

### 3.5 Reuse Manager 1 carefully

Manager 1 already has significant technical components. Candidate references include:
- node inventory and extracted schemas;
- source-pinned provenance manifest;
- graph, layer and pair validators;
- generic two-endpoint compiler;
- modular linear tunnel composer;
- dedicated topology builders;
- protocol-specific templates;
- exact installed-Core capability profiles;
- Agent pairing and multi-tunnel deployment logic.

However, copying every Manager 1 component into Manager 2 would recreate the difficult product. Select only components that support the simple user journey. The user-facing domain model should be Recipe/Goal/Inputs/Result—not Node/Graph/JSON.

Create adapters around proven logic where useful. Avoid coupling the Manager 2 Recipe API to Manager 1's internal API accidentally.

### 3.6 Technical implementation direction

Manager 1 uses a Python/FastAPI backend and React/TypeScript frontend. Reusing the same broad stack is a reasonable starting candidate because the owner already has an established codebase in that ecosystem. Still inspect the current Manager 2 repository and make a deliberate decision before adding frameworks or copying code.

The implementation should favor:
- a small, well-defined backend;
- a Recipe interface with typed input/output contracts;
- a deterministic registry;
- reusable generation and validation services;
- a simple Wizard frontend;
- clear test fixtures and golden generated configurations;
- no runtime plugin-loading mechanism in the first version.

Do not build an elaborate generic framework before the first end-to-end Recipe proves its value.

---

## 4. Important UX and architecture decisions to preserve

### 4.1 User-first labels

Use plain terms. Examples:
- “Server address” instead of “TcpConnector address”;
- “Port that users connect to” instead of “listener node port”;
- “Final service address” instead of “terminal connector”;
- “Connection direction” with a sentence explaining it, rather than expecting the user to know reverse-tunnel terminology.

The exact Persian wording should be reviewed for naturalness. Do not translate protocol names literally if that makes them less understandable; explain them briefly.

### 4.2 Recommend; do not overwhelm

If a user selects a goal and only one safe supported Recipe is suitable, recommend that one. If there are multiple legitimate options, show a small comparison based on practical differences. Do not present an exhaustive protocol catalog by default.

### 4.3 No arbitrary Node combinations

Some Nodes have strict counterparts, adjacency rules, layer restrictions or topology-specific semantics. Not every combination is valid.

Manager 2 must offer only known-valid Recipe topologies. New recipes are added individually, audited against official docs/source, and tested. A free-form Node graph is not the normal generator.

### 4.4 No fixed geography

Do not hard-code Iran versus foreign server, country labels, providers, VPS brands or assumed network direction. The same Recipe should use neutral endpoint roles and user-provided addresses. A Recipe may be direction-specific if WaterWall semantics require it, but the UI must explain the actual data path.

### 4.5 English-only product UX

All product UI copy must be English and left-to-right. Do not add Persian labels, RTL layout, or a product language selector. Put Persian explanations and tutorials in the separate GitHub documentation area under `docs/fa/`. Protocol names may remain in their official English form.

### 4.6 No unsupported time-to-complete claim

A short workflow is a goal. A claim such as “create a tunnel in 3 minutes” is not verified until genuine novice testing has been run and results recorded. Include usability tests in the roadmap.

---

## 5. Safe deployment direction

The user ultimately wants the Manager to make tunnel creation easy, not merely to download JSON. But deployment is a later engineering layer, and safety must not be sacrificed.

### 5.1 Separate Build and Deploy maturity

Initial MVP:
- build Client and Server configurations;
- validate them;
- show what each file is for;
- allow safe downloads or transfer;
- make clear that generation is not activation.

Later:
- connect the two endpoints through a narrow, authenticated mechanism;
- verify exact Manager/Agent identity and role;
- stage both configurations;
- preserve verified backups;
- confirm the intended target and maintenance action;
- deploy using explicit and bounded operations;
- verify service status and protocol/application health;
- roll back only the exact known Manager-owned generation if a deployment fails.

### 5.2 Endpoint onboarding is an open design question

Manager 1 has a per-server Manager and a pairing/Agent system. That may be reusable, but it can be too complex for the beginner.

Before implementing, compare possible onboarding models:
- install Manager on each server and pair them with a simple one-time code;
- one Manager plus a narrowly scoped remote Agent on the other server;
- a guided SSH bootstrap with explicit credentials/consent and strong limitations;
- build/download-only first release, with deployment onboarding later.

Choose the fewest user steps that still preserves a strong security boundary. Do not implement generic remote root shell access. Do not request or store SSH passwords unnecessarily. A one-time code must not be treated as encryption or peer authentication unless the protocol actually proves identity.

### 5.3 Ownership and authorization

Never take over an existing unmanaged WaterWall installation, service, configuration or tunnel just because it is present.

Before a future Manager-owned deployment:
- identify exactly which Core binary and service belong to this Manager;
- verify ownership metadata and paths;
- refuse ambiguous resources;
- never modify unrelated tunnels;
- use backups and atomic writes;
- keep a precise rollback generation;
- require explicit confirmation for disruptive live actions.

Repository permission is not permission to deploy on a real VPS. The owner must explicitly approve the exact live hosts and operation before any real-server modification or traffic cutover.

### 5.4 No arbitrary remote commands

Do not add a generic remote shell or arbitrary command endpoint. Remote work must use typed, allowlisted operations with authentication, identity binding, role scoping, replay protection, bounded inputs, audit and fail-closed behavior.

### 5.5 Security decisions not yet inherited from Manager 1

Do not automatically copy every Manager 1 product constraint into Manager 2. Fixed port defaults, one-admin setup and per-server deployment model must be evaluated against Manager 2's own requirements. The HTTP-only panel contract is not open for reconsideration: the explicit Manager 2 owner decision recorded below requires direct-IP HTTP access and forbids making HTTPS, a domain, DNS, or a reverse proxy mandatory.

The security principles themselves remain mandatory: protect secrets, authenticate remote operations, do not expose private keys, do not use arbitrary root execution, and do not claim security properties that are not implemented.

---

## 6. What is known about Manager 1 — technical background

This section is a reference inventory, not a plan to copy Manager 1's UI.

### 6.1 Stack and project structure

- Backend: Python, FastAPI.
- Frontend: React + TypeScript + Vite.
- Catalog: JSON inventory, JSON Schemas and source-pins.
- CI: GitHub Actions for backend tests, frontend build/e2e, shell and uninstall integration; CodeQL and Dependency Review workflows.

### 6.2 Catalog and config correctness

Manager 1 contains:
- a documented public configurable-node inventory of 96 node types;
- 96 extracted schemas;
- source-pinned provenance to WaterWall-Docs and WaterWall Core commits;
- global Core settings reference;
- schema workbench;
- graph, layer and protocol-pair validation;
- a generic two-endpoint compiler;
- exact artifact-bound Core capability profiles for selected official builds.

Important limitation: a schema generated from documentation does not prove a specific binary includes that node. Exact build support must be verified separately.

### 6.3 Existing tunnel builders and examples

Manager 1 has dedicated builders/templates for several families, including:
- simple and encrypted TCP;
- linear stream modules such as Encryption, Header, Mux, Obfuscator, TLS and Reality;
- SOCKS5 and HTTP local proxy;
- VLESS/TLS, VMess/TLS, Trojan/TLS and VMess/WebSocket/TLS;
- QUIC, KCP, UDP-over-TCP, ENet and GNS;
- RTMP/RTMPS;
- TCP Reverse;
- ConnectionStripe multi-path;
- Half-Duplex TCP over TLS;
- WireGuard static-peer packet mode;
- WireGuard account-backed connection mode;
- packet-to-connection gateway / Router.

This list must not be interpreted as a statement that all combinations work on all Core versions. Each builder has specific topology and capability requirements.

### 6.4 Multi-server infrastructure

Manager 1 has:
- Manager identity and peer registry;
- one-time invitation/pairing;
- Ed25519 identity;
- a Noise-based bootstrap exchange;
- TLS 1.3 mutual authentication for normal Agent operations;
- role-scoped remote operations;
- multi-tunnel design storage;
- two-host Prepare/Commit/Verify/Server-first Activate/Health/Rollback coordination.

This is technically valuable but may be too much to expose in the beginner workflow. If reused, put it behind an extremely simple pairing flow.

### 6.5 Operational management

Manager 1 contains Manager-owned Core lifecycle, restricted privileged helper, backups, restore, upgrades, uninstall, logs/metrics, operation history and sanitized diagnostics. Its ownership checks and safety boundaries are good references.

### 6.6 Manager 1 repository state observed during this conversation

- Repository: hatinati2/WaterWall-Manager.
- Default branch: main.
- Observed branch head: 3339ff11d4ad1bfef4813fe58fbad5842063eff0.
- The repository was readable through the connected GitHub integration and reported pull/push/admin permissions for the owner.
- Recent commit at the observed head: “test: cover rejected Noise pairing sessions (#275)”, dated 2026-12-15.
- Full CI/CodeQL/Dependency Review success was observed for a recent preceding baseline (a1f4f61782ce308d515c19764a0cad61d1efbd0b), including backend, frontend, shell, uninstall integration and CodeQL jobs. Do not claim these exact successes belong to the newer head unless rechecked.
- The current main branch and latest workflow runs must always be re-read before future claims.

### 6.7 Important Manager 1 documents to consult

- docs/MASTER-PROJECT-HANDOFF.md
- docs/PRODUCT-SCOPE.md
- docs/PROJECT-PRINCIPLES.md
- docs/ARCHITECTURE.md
- docs/ROADMAP.md
- docs/BEGINNER-TUNNEL-WIZARD.md
- docs/MODULAR-TUNNEL-BUILDER.md
- docs/PAIR-CONFIG-COMPILER.md
- docs/DUAL-ENDPOINT-VALIDATION.md
- docs/TUNNEL-LIBRARY.md
- docs/MULTI-TUNNEL-DEPLOYMENT.md
- docs/PRODUCT-TEST-MATRIX.md
- docs/CATALOG-PROVENANCE.md
- docs/INSTALLED-CORE-CAPABILITY-PROFILES.md
- docs/AGENT-PAIRING.md
- docs/SECURITY.md
- docs/NON-PRODUCTION-OPERATIONAL-ACCEPTANCE.md

Do not read only README and infer the rest. Inspect relevant implementation and tests when reusing functionality.

---

## 7. Manager 2 current state and work history

### 7.1 Repository state

At the start of this work, GitHub metadata reported Manager 2 size 0 and a Git tree request returned HTTP 409 “Git Repository is empty.” This means there was no source code or commit to extend at that point.

The first commit establishes project documentation and a clear roadmap. Implementation should proceed in small changes after this product direction has been understood.

### 7.2 Previous local-only prototype report

A prior assistant turn reported preparing a local ZIP/Patch prototype with:
- a small Recipe Registry;
- two illustrative recipes called tcp.forward and tcp.encrypted;
- FastAPI endpoints to list/get/build recipes;
- an adapter boundary to Manager 1 validation logic;
- a reported 15-test local suite;
- deployment intentionally disabled.

However:
- this prototype was not committed or pushed to Manager 2;
- its code has not been independently re-audited in the current repository;
- it may not reflect the newly clarified beginner-first UX;
- do not treat it as canonical or merge blindly;
- retrieve and inspect it if available, then revise it to fit this brief before reuse.

### 7.3 What counts as implementation

Only files and commits visible in the current Manager 2 GitHub repository count as repository implementation. Do not claim backend, frontend, Recipe Engine, API, tests, or deployment functionality until those are actually committed and verified.

---

## 8. Proposed roadmap — simple product first

The roadmap is deliberately incremental. Do not attempt to support every WaterWall node and every possible topology before making one workflow genuinely easy.

### Phase 0 — Product definition and UX validation

Goals:
- preserve the owner's simple-use requirement in this document;
- map user goals to supported use cases;
- design one plain-language end-to-end journey;
- identify exactly what information the user must enter;
- decide which fields can be generated automatically;
- define clear English wording and LTR layout;
- list the top novice confusions to prevent.

Deliverables:
- user journey diagrams or written flows;
- first-screen wireframe;
- simple terminology glossary;
- clear MVP scope and explicit non-goals;
- initial success criteria.

Exit gate: the owner agrees that the normal flow is understandable without WaterWall expertise.

### Phase 1 — Technical audit and minimal architecture

Goals:
- inspect Manager 1 source, tests and docs for reusable logic;
- inspect the official WaterWall Core and docs at current pinned commits;
- choose the initial stack and API contract;
- define Recipe schema and registration contract;
- keep the design small; avoid a generic framework for its own sake.

Deliverables:
- architecture note;
- Recipe interface/schema;
- registry and version compatibility model;
- generator and validator boundaries;
- testing strategy and golden fixtures.

Exit gate: a single Recipe can generate both endpoints deterministically and be statically validated.

### Phase 2 — First working Recipe Engine

Start with only one or two uncomplicated, well-documented, high-value recipes. Candidate pilots may include TCP service forwarding and encrypted TCP, but audit current Manager 1 implementations and official docs before final selection.

Implement:
- fixed allowlisted recipe registry;
- typed form/input model;
- safe default handling;
- automatic secret generation where appropriate;
- matching Client and Server generators;
- explicit pair mappings;
- input/schema/graph/pair validation;
- clear ordinary-language errors;
- deterministic output and golden tests.

Do not add arbitrary Node composition or runtime import of user-selected code.

Exit gate: generated artifacts match official examples/constraints and negative tests reject invalid input/pairs.

### Phase 3 — Beginner-first Wizard UI

Implement the actual differentiator:
- intent-first start screen;
- small number of clearly described choices;
- server input screen;
- dynamic form from the selected Recipe's human-facing field schema;
- recommended/default selection;
- visible but brief warning and limitation descriptions;
- result page with two clearly labeled endpoint outputs;
- no raw Node palette or raw JSON in the normal flow.

Test with people who do not know WaterWall.

Exit gate: a novice can complete the target scenario without external docs, terminal commands or help from a network engineer.

### Phase 4 — More recipes and intelligent filtering

Add recipes one by one based on user demand and official source evidence. Candidate families from Manager 1 include TLS, Reality, reverse, UDP, WireGuard, Half-Duplex and Multi-Path. Do not add a family simply because a Node exists.

For each Recipe:
- confirm official topology and required endpoint roles;
- confirm exact pairing and adjacency;
- implement generator and counterpart checks;
- define key/secret handling;
- define Core build compatibility;
- test positive, negative, boundary and compatibility cases;
- add plain-language limitations.

Exit gate: every visible option is a complete validated user outcome, not a loose combination of Nodes.

### Phase 5 — Easy two-server onboarding

Design the simplest secure way to identify and authorize the two endpoints.

Prioritize user-friendly one-time pairing or an equivalent low-friction model. Reuse Manager 1 Agent concepts where appropriate, but hide technical certificate/identity details from beginners. Do not silently deploy or open firewall ports.

Exit gate: the user can connect the two intended servers without manually exchanging private keys or pasting complex JSON.

### Phase 6 — Safe guided deployment

Only after static generation and pairing are reliable:
- exact host and Manager ownership checks;
- verify installed Core artifact and exact supported capability;
- preflight destination/listener conflicts;
- back up current Manager-owned state;
- stage both endpoint configurations;
- require explicit deployment confirmation;
- activate in a safe order appropriate to the Recipe;
- perform transport-appropriate health checks;
- verify controlled application payload;
- rollback exact generation on failure;
- make uncertain distributed outcomes visible.

No production VPS changes unless the owner separately authorizes the exact operation and hosts.

Exit gate: controlled, authorized non-production acceptance succeeds for the selected Recipe, including failure and rollback cases.

### Phase 7 — Recipe library expansion and ongoing maintenance

- add remaining documented/valuable recipes gradually;
- update source pins and schemas when upstream changes;
- audit new Core builds/assets individually;
- tie Recipe compatibility metadata to exact evidence;
- provide simple import/export or backup when needed;
- retain backwards compatibility for Manager 2 formats once released.

Exit gate: each new Recipe has independent evidence and regression tests.

### Phase 8 — Usability, reliability and release

- perform real novice usability sessions;
- measure task completion, time, error frequency and warning comprehension;
- test on supported browsers and server architectures;
- verify install, upgrade, backup, recovery and uninstall behavior;
- verify logs and diagnostics never leak secrets;
- publish a precise feature/support matrix;
- do not call production-ready until relevant evidence exists.

---

## 9. Definition of done for the product

The project is not “done” merely because it has a Recipe Engine.

A meaningful first release should let a non-expert:
1. open the panel and understand what it does;
2. choose the desired outcome using plain words;
3. enter the minimum necessary server/port information;
4. select the recommended method without learning protocol internals;
5. generate correctly matched Client and Server configurations;
6. see a clear validation report and understand what remains to be done;
7. follow the guided transfer/deployment flow when that phase is implemented;
8. see accurate status and meaningful failure recovery.

Engineering acceptance must separately cover recipe correctness, both endpoint graphs, pair compatibility, exact Core capability, configuration acceptance, actual service operation, real protocol/application traffic, rollback, security and novice usability.

---

## 10. Repository collaboration and working rules

### 10.1 Before every coding task

1. Check that the GitHub tools are actually available in the current conversation.
2. Verify repository metadata, branch, current HEAD and tree state.
3. Read the relevant files in Manager 2.
4. Read the corresponding Manager 1 implementation/docs/tests.
5. Check official WaterWall source/docs for every WaterWall-specific assumption.
6. Make a short implementation plan and identify which checks will prove it.
7. Keep changes scoped and do not overwrite newer commits.

### 10.2 During development

- Work in small, reviewable changes.
- Use deterministic, typed contracts.
- Add tests with each Recipe.
- Prefer source-backed examples and golden configs.
- Run relevant tests and CI.
- Update README, architecture, roadmap and this handoff when facts change.
- Make commits only after inspecting diffs and tests.
- Never claim a commit or push succeeded without returned GitHub confirmation and a follow-up read of the branch/file.

### 10.3 Access-loss protocol

If GitHub tools are missing, repository operations fail, or push/write permission is denied:
- stop repository modifications;
- tell the owner immediately which capability failed (read, branch, write, PR, merge);
- do not pretend the connection is working merely because public GitHub pages load;
- do not ask for password or personal access token in chat;
- continue only with independent local design/research work when useful.

When tools are present, verify write capability with repository metadata or an appropriate non-destructive authenticated operation. A repository permission field showing push/admin is strong evidence; a successful actual write is the definitive commit test.

### 10.4 What not to do

- Do not turn Manager 2 into a clone of Manager 1's complex UI.
- Do not present Node types as the primary user choices.
- Do not create a giant form with dozens of fields.
- Do not support arbitrary Node combinations.
- Do not promise every WaterWall feature in the first release.
- Do not introduce a plugin marketplace in the MVP.
- Do not add arbitrary remote command execution.
- Do not silently copy Manager 1 constraints without reviewing Manager 2's product requirements. Manager 2's direct-IP HTTP-only panel contract is an explicit, mandatory owner decision and must not be changed.
- Do not deploy to real hosts without explicit authorization.
- Do not confuse CI/static validation with a working tunnel.

---

## 11. Current next task for a new conversation

The next assistant should begin by recognizing:

“Manager 1 is our technical reference, but it is too difficult for ordinary users. Manager 2 will hide WaterWall complexity behind a simple goal-based Wizard and tested Recipes. I will not expose Nodes, graphs or JSON in the normal flow.”

Then:

1. Verify GitHub integration availability and write permissions again.
2. Read this document and the current Manager 2 README.
3. Inspect the Manager 2 branch and current commits.
4. Audit the simplest proven Manager 1 TCP recipe and relevant tests against the official WaterWall documentation/source.
5. Design/build the first minimal end-to-end user journey: goal → inputs → matched configs → validation.
6. Do not start with the entire catalog, Agent deployment, or advanced graph editor.
7. Keep the owner informed immediately if GitHub access disappears.

**The owner does not want another professional-only technical panel. The owner wants WaterWall's capabilities to become understandable and usable by ordinary people. That is the product.**


## Owner decision — one-step panel + Core installation (2026-12-17)

The normal Manager 2 installation must install the panel and the official WaterWall Core together. A separate manual Core installation is unacceptable friction for ordinary users. Pin a specific official Core release per supported architecture, verify its published SHA-256 digest and executable version before installation, and show its installed version/status in the authenticated panel. The separate manual Core guide may remain only as an optional recovery/advanced reference.

Installing Core does not by itself mean a tunnel is configured or running. The current panel explicitly applies an allowlisted Recipe to the chosen local endpoint, writes the corresponding Core configuration, and starts the managed local Core service. It can export a strictly validated partner package for the other Manager 2 installation to import; it does not yet deploy that package remotely through an SSH Agent. The panel offers Start/Stop/Restart only for its own local Core service. Never open firewall ports or change routes/sysctl/interfaces as a side effect of install or apply.

The first integrated release pins official WaterWall Core v1.6.4 for Linux x64 and ARM64, and verifies the official release SHA-256 and executable version.

## Owner decision — direct HTTP panel URL (2026-12-17)

The installed panel URL must be `http://SERVER_IP:PORT/PRIVATE_PATH/`. This is mandatory: direct IP access, an explicitly selected free TCP port, a random installer-generated URL path, no mandatory domain/DNS, and no HTTPS requirement. The API, UI assets and downloads must all be mounted beneath this exact prefix. The private path must not appear in HTTP access logs.

The installer must provision a single administrator, a strong password hash, a high-entropy Session signing secret, and a private environment file. Use Session cookies and CSRF checks. HTTP does not encrypt credentials or cookies; require a clear installer warning and document source-IP firewall allowlisting or trusted VPN use. Do not open firewall rules automatically.


## Implementation snapshot — 2026-12-17

The current development branch contains the first encrypted TCP forwarding Recipe, an English-only LTR panel with a beginner Wizard and Logs & Diagnostics, a path-mounted single-admin HTTP API, and an Ubuntu 24.04+ installer. Persian guides live under `docs/fa/`. See the root README and `docs/DEVELOPMENT.md` for current branch details. The current Draft PR is not merged.

The latest completed PR-head CI ([run 50119650360](https://github.com/hatinati2/WaterWall-Manager2/actions/runs/50119650360), commit `5fe94b5e50e8dd94973810ef1b6aa46a5ff9f970`) passed 60 backend unit tests, the frontend production build, and the complete isolated installer smoke test. The smoke test installs the pinned official Core v1.6.4 with the panel, verifies the published SHA-256 and executable version, authenticates to the private-path panel, applies the canonical pair, starts two independent Core processes under the restricted service account, transmits binary TCP data through the encrypted chain, verifies byte-exact echo, then exercises Start, Restart and Stop. The backend suite also tests a successful `/api/core/import` request using a separate second-panel runtime directory and a controlled service stub. This is not yet a full two-VPS deployment with two independent Manager 2 systemd installations or public-network reachability.

The current panel workflow is role-first: apply Client or Server to the local Core, download the validated partner package, transfer it privately, import it in the other server's Manager2 panel, and manage the local Core service with Start/Stop/Restart. No SSH Agent or automatic remote endpoint deployment exists yet. The control broker uses a UID-checked Unix socket and fixed systemd actions; the panel itself has no sudo permission.
