# Security Policy

## Scope
This policy governs the **Multi-Agent AI Content Personalization Engine** (`ai-content-personalization`). Detailed controls, STRIDE threat model, and incident playbooks live in [docs/security/SECURITY_REQUIREMENTS.md](./docs/security/SECURITY_REQUIREMENTS.md).

## Reporting a Vulnerability
Do **not** open public issues containing exploit details, credentials, or personal data. Report suspected vulnerabilities privately to the Project Owner via GitHub Security Advisories or direct maintainer contact, including:
- Affected component/endpoint/document
- Steps to reproduce (using synthetic data only — never real user accounts or production data)
- Potential security impact

## Non-Negotiable Rules
1. Never commit `.env` files, API keys, OAuth secrets, OTP peppers, session secrets, or cloud credentials.
2. Never store session tokens in browser `localStorage`/`sessionStorage` or return them in API JSON responses.
3. Never disable security checks, CSRF validation, ownership predicates, or CI scanners to make builds pass.
4. Never suppress dependency or SAST findings without documented risk acceptance (`docs/security/RISK_ACCEPTANCE.md` with owner and expiry).
5. Treat uploaded documents, topic inputs, learning objectives, and written feedback as untrusted data.

## Accidental Secret Exposure Procedure
1. Stop using the exposed credential immediately.
2. Revoke or rotate it at the provider (including `hmac_key_id` key-ring if OTP pepper is affected).
3. Investigate git history, CI logs, and artifacts for exposure scope.
4. Remove from accessible locations (history rewrite only with explicit human approval).
5. Audit access logs for unauthorized usage.
