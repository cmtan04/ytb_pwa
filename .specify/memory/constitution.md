# yt-music-pwa Constitution

## Core Principles

### I. iOS Safari PWA Reliability First
Playback, background audio continuity, lock-screen media controls, and Add-to-Home-Screen UX MUST prioritize iOS Safari constraints (separated audio/video modes, seekable media streaming, synchronized mode switching).
**Rationale**: Primary target device is an iPhone without macOS/Xcode sideloading; iOS Safari suspends background `<video>` elements unless dedicated audio playback and Media Session metadata are properly handled.

### II. Simplicity & Minimal Footprint (YAGNI)
Codebase MUST stay lean and fast over 4G/5G mobile networks. Standard library and native browser capabilities MUST be preferred over heavy frameworks or speculative abstractions; every external dependency MUST be justified in `plan.md`.
**Rationale**: Personal PWA usage over cellular connections requires minimal payload size, fast cold loads, and zero unnecessary operational overhead.

### III. Security by Default for Remote Access
Any endpoint exposed beyond localhost MUST enforce personal authentication (PIN/session) and fail closed. Secrets, PINs, and credentials MUST NEVER be hardcoded or committed; all sensitive values MUST come from environment configuration.
**Rationale**: Exposing a personal media server to the internet over 4G/5G creates unauthorized access and bandwidth abuse risks without strict default-deny access controls.

### IV. Test-First & Verifiable Contracts (NON-NEGOTIABLE)
Non-trivial backend routes, media streaming headers, real-time TV pairing/sync protocols, and durable storage logic MUST have automated verification written before or alongside implementation, backed by explicit contracts in `specs/<###-feature>/contracts/`.
**Rationale**: Cross-layer interactions (HTTP Range streaming, WebSocket state sync, SQLite persistence) fail silently or regress subtly without contract-backed automated tests.

### V. Resilient Degradation & Data Durability
User playlists MUST persist durably server-side (not solely in ephemeral browser storage vulnerable to iOS Safari eviction). Upstream media source failures, network transitions (Wi-Fi ↔ 4G/5G), and TV remote disconnects MUST recover gracefully with clear user feedback.
**Rationale**: iOS Safari periodically evicts client-side PWA storage, and mobile networks frequently drop or switch interfaces mid-session.

## Technical & Operational Constraints

- **Unified Deployment Target**: Single unified codebase MUST run both locally on Windows with a tunnel (supporting home/LAN usage) and on a 24/7 VPS/Cloud host without code forks.
- **Explicit v1 Scope Boundaries**: Offline media downloads and YouTube account login/sync are explicitly out of scope for v1 unless amended in a future feature specification.
- **Repository Layout Hygiene**: Spec Kit artifacts MUST live in `.specify/` and `specs/<###-feature>/`; runtime agent configuration MUST live in `.agents/`.

## Development Workflow & Quality Gates

- **Spec Kit Sequential Lifecycle**: Feature development MUST follow `specify` → `clarify` → `plan` → `checklist` → `tasks` → `analyze` → `implement` → `converge` → independent review & verification.
- **Branch Discipline**: Feature work MUST happen on feature branches (`###-<feature-name>`); direct commits to `main`, `master`, `dev`, or `develop` are prohibited.
- **Clean Commit Hygiene**: Temporary test scripts and generated artifacts MUST be removed before committing; `git push` MUST NEVER run without explicit user approval.

## Governance

- This constitution supersedes ad-hoc development practices for `yt-music-pwa`.
- Amendments require explicit rationale, documented impact in the Sync Impact Report, and user approval, incrementing `CONSTITUTION_VERSION` via semantic versioning (`MAJOR`: incompatible principle removals/redefinitions; `MINOR`: new principles or material guidance expansion; `PATCH`: clarifications and typo fixes).
- Compliance with Core Principles, Constraints, and Workflow Gates MUST be verified during `/speckit-plan`, `/speckit-analyze`, and final independent spec review.

**Version**: 1.0.0 | **Ratified**: 2026-12-14 | **Last Amended**: 2026-12-14
