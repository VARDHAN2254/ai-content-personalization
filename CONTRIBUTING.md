# Contributing Guide

This project uses a contract-first, modular-monolith development model with **four specialized coding-agent roles** and mandatory human approval gates. See [docs/requirements/AGENT_TASK_ALLOCATION.md](./docs/requirements/AGENT_TASK_ALLOCATION.md) for the full ownership matrix.

## Branching & Pull Request Workflow
1. **Never push or merge directly into `main`.**
2. Start from an approved issue with clear acceptance criteria (`AC-*`).
3. Create a short-lived feature branch: `<type>/<area>-<short-description>` (e.g., `feat/backend-health`, `feat/frontend-shell`, `feat/ai-schemas`, `test/auth-integration`).
4. Modify **only** files inside your assigned ownership boundary unless cross-boundary edits are explicitly approved.
5. Keep changes small, typed, tested, and aligned with `contracts/openapi.yaml` and `contracts/agent-schemas/`.
6. Run relevant local checks and attach real execution results (never fabricate test output).
7. Open a pull request against `main` and wait for required CI checks and human review approval.

## Mandatory Human Approval Gates
Do not proceed without explicit Project Owner approval before:
- Changing architecture, API contracts, or database schemas (`contracts/**`, `backend/migrations/**`)
- Adding or upgrading major dependencies (verify maintained versions & commit lockfiles)
- Selecting paid external services or accessing production resources
- Running destructive commands or changing security policies
- Merging into `main` or deploying to production

## PR Checklist
- [ ] Linked issue ID & `AC-*` criteria
- [ ] Only owned files modified (or approved exception noted)
- [ ] Zero secrets or `.env` files staged
- [ ] Dependency changes justified and locked
- [ ] Tests executed with real output reported
- [ ] Security and migration impacts documented
