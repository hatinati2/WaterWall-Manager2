# WaterWall Manager 2

**A simple, beginner-first control panel for the official WaterWall networking core.**

The central promise: users explain what they want to achieve, enter only the essential server and port details, choose a recommended method when needed, and let the Manager generate matching configurations for both ends. Ordinary users should not need to understand WaterWall Nodes, graph topology, JSON, or Client/Server pairing rules.

This repository is the new implementation. The previous project, [WaterWall-Manager](https://github.com/hatinati2/WaterWall-Manager), is a technical reference—not the user-experience model to copy.

## Project handoff and product definition

Read these documents before making project changes:

1. [Complete Master Handoff — architecture, history, status, decisions, safety rules, and roadmap](docs/MASTER-HANDOFF.md)
2. [Product Vision and detailed implementation notes](docs/PRODUCT-VISION-AND-HANDOFF.md)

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

## Current repository status

The current main branch contains the initial documentation foundation. It is not yet a working Manager application. Backend, frontend, Recipe Engine, APIs, automated tests, installation and deployment must be marked implemented only after code and tests exist in this repository.
