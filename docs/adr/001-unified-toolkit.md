# ADR 001 — One Python toolkit

**Accepted for Phase A.5** — The owner approved a unified source layout before Factory work. The
[migration specification](../migration.md) proposes the implementation details. Current paths remain
documented in [repository architecture](../architecture.md).

## Decision

Use one regular Python package under `src/toolkit/`, Python 3.10+, one product and one catalog-led
release lifecycle. This supersedes the split between runtime code and maintainer implementations in
`tooling/`. Keep documented commands usable from a checkout without installing a Python
distribution.

Start with modules. Group Teams, evaluation and release because each already coordinates several
implementations with distinct callers. Keep component resources beside their owner where discovery
and distribution allow it. Keep the installer usable offline with the standard library alone. Keep
native Codex and Claude Code execution independent from optional integrations. Offline tests must
exercise both execution paths without invoking either client.

## Consequences

Keep `skills/` fixed for plugin discovery and relative links. Preserve root metadata and platform
files. Retain only compatibility entry points under legacy implementation paths. The source tree
does not establish a wheel, service, additional release stream or plugin framework.
[ADR 002](002-factory.md) covers Factory configuration.
[ADR 003](003-authority.md) covers proposed authorization controls.
