# Security Policy & Hardening Summary

See [docs/SECURITY.md](docs/SECURITY.md) for the full security architecture.

## Key Controls

- **Authentication & Sessions:** PBKDF2-SHA256 password hashing (`150,000` iterations), session regeneration on login/registration, `HttpOnly`, `SameSite=Strict`, and optional `Secure` (`COOKIE_SECURE=1`) cookies.
- **Authorization & Admin Separation:** Strict `@admin_required` checks on all `/admin*` routes; contestants receive `403 ACCESS DENIED`.
- **Injection & XSS Prevention:** Parameterized SQLite queries everywhere; Jinja2 auto-escaping; strict Content Security Policy (`default-src 'none'; script-src 'self'; style-src 'self'; frame-ancestors 'none'`) with zero inline scripts or event handlers.
- **CSRF Protection:** Per-session `csrf_token` verified on all state-changing forms and authenticated JSON APIs.
- **File Download Security:** Fixed allow-list (`ghost_telemetry.csv`, `vector_telemetry.csv`, `starmap.png`); path traversal and `.hashes.json` return `404`.
- **Flag Protection:** Challenge flags and master coordinates are stored and compared only as normalized SHA-256 hashes via `hmac.compare_digest`.
- **Container Isolation:** Non-root `ctf` user, `read_only: true` root filesystem, `cap_drop: ALL`, `no-new-privileges: true`, 256 MB memory limit, 128 PID limit, 1.0 CPU limit, loopback-only default port binding.
