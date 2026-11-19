# Security Policy

## Supported versions

Cerno is pre-1.0. Only the latest release receives security fixes.

## Reporting a vulnerability

Please **do not** open a public issue. Report privately through GitHub's
[private vulnerability reporting](https://github.com/moh1tt/cerno/security/advisories/new).

We aim to acknowledge reports within 3 days and to ship a fix or mitigation within 30 days for confirmed issues.

## Scope notes

Cerno is self-hosted and binds to `127.0.0.1` by default. Particularly relevant reports include: API keys reaching the browser or logs, authentication bypass in LAN mode (`CERNO_PASSWORD`), path traversal in the data directory, and unsafe deserialization in plugins or datasets.
