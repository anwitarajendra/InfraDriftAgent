# Contracts

`src/common/models.py` is the source of truth. This file explains how data flows.

Watcher -> `ChangeEvent` -> Scanner -> `Finding` -> Patcher -> `Patch` -> Validator
-> `ValidationResult` -> Evidence -> `EvidenceBundle` -> PR bot.
The orchestrator tracks each end-to-end attempt as a `Run`.

Rules:
- Components only talk to each other through these models.
- Adding an optional field needs one review. Renaming or removing a field needs both of us to agree first.
