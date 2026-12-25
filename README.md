# Multi-Agent AI Content Personalization Engine

An AI-powered educational platform that dynamically personalizes learning content according to each learner's preferences, knowledge level, learning objectives, and feedback.

> **Project Status:** Phase 1 approved and merged to `main`. **Phase 2 (Project Foundation)** is active on a feature branch (`BACK-01`, `BACK-02A`, `BACK-02B`). No application runtime code has been implemented yet.

## Supported Modes
- **Mode A — Topic-Based Content Generation:** Generates immutable baseline educational content from a topic and adapts/validates it for the learner.
- **Mode B — Document-Based Personalization:** Securely ingests `PDF`, `DOCX`, and `TXT` files into private object storage, extracts normalized sections inside an isolated parser sandbox, and produces source-grounded personalized lessons.

## Approved Technology Stack
- **Frontend:** React, TypeScript, Tailwind CSS
- **Backend:** Python, FastAPI, Pydantic
- **Database:** Neon PostgreSQL, SQLAlchemy, Alembic
- **AI Orchestration:** LangGraph (5 application agents: Preference, Adaptation, Validation Checklist, Delivery, Feedback)
- **Document Processing:** PyMuPDF, `python-docx`
- **Testing:** Pytest, HTTPX, Vitest, Playwright
- **Auth (`DEC-03` Option A):** Google OIDC (`Authlib`) + PostgreSQL DB-backed `HttpOnly` sessions + hashed Email OTP

## Repository Layout
```text
├── contracts/
│   ├── openapi.yaml           # Minimal approved API contract (BACK-02A)
│   └── agent-schemas/         # AI-agent JSON Schemas (BACK-02B)
├── docs/
│   ├── requirements/          # SRS, roadmap, 4-agent allocation, acceptance criteria
│   ├── architecture/          # System architecture, API contracts, agent workflow
│   ├── database/              # Neon PostgreSQL design & migration ordering
│   ├── security/              # Threat model, controls, incident playbooks
│   └── testing/               # Test strategy, CI gates, Golden-Set evaluation plan
├── .env.example               # Placeholder configuration only (never commit .env)
├── .gitattributes             # Consistent LF line endings
├── .gitignore                 # Excludes secrets, caches, build artifacts
├── CONTRIBUTING.md            # Four-agent workflow & PR rules
└── SECURITY.md                # Security policy & secret incident procedure
```

## Key Documentation
- [SRS](./docs/requirements/SRS.md)
- [Architecture](./docs/architecture/ARCHITECTURE.md)
- [API Contracts](./docs/architecture/API_CONTRACTS.md)
- [Agent Workflow](./docs/architecture/AGENT_WORKFLOW.md)
- [Database Design](./docs/database/DATABASE_DESIGN.md)
- [Security Requirements](./docs/security/SECURITY_REQUIREMENTS.md)
- [Test Strategy](./docs/testing/TEST_STRATEGY.md)
- [Development Roadmap & Decisions](./docs/requirements/DEVELOPMENT_ROADMAP.md)
- [Four-Agent Task Allocation](./docs/requirements/AGENT_TASK_ALLOCATION.md)
- [Acceptance Criteria](./docs/requirements/ACCEPTANCE_CRITERIA.md)

## Quick Local Setup Notes (Phase 2+)
1. Copy `.env.example` to `.env` and populate local-only development placeholders. Never commit `.env` or use production credentials locally.
2. Application scaffolding (`frontend/`, `backend/`, `.github/workflows/`) follows in subsequent Phase 2 tasks (`BACK-03`–`BACK-08`).
