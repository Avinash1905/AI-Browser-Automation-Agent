# Security Policy & Controls

## Guardrails

- **Scheme allowlisting:** Browser session navigation and task URLs restrict schemes strictly to `http` and `https`. Non-HTTP schemes such as `javascript:` or `file:` are rejected with validation errors.
- **Human-in-the-loop approvals:** Goals containing high-risk actions (`purchase`, `checkout`, `transfer`, `delete`, `pay`, `drop`, `submit order`) automatically pause in `awaiting_approval` until explicitly approved.
- **HTTP hardening:** Default responses include `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy`, `Cache-Control: no-store`, `Content-Security-Policy`, and `Permissions-Policy`.
- **Header sanitization:** Incoming `X-Request-ID` values strip control characters (`\r`, `\n`, ASCII control bytes) and are length-bounded to prevent header injection and log forging.
- **Rate limiting:** Sliding-window per-client throttling protects API routes while exempting `/health` and `/ready` probes.
- **Least-privilege containers:** Production Docker and Kubernetes manifests run as non-root UID 1000 with `readOnlyRootFilesystem: true`, `allowPrivilegeEscalation: false`, `automountServiceAccountToken: false`, and all Linux capabilities dropped.

## Reporting Vulnerabilities

Please do not open public issues for suspected security vulnerabilities. Report them privately to the repository maintainers with reproduction steps, impact assessment, and affected version.
