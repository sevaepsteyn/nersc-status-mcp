# Security

## Reporting

Please report vulnerabilities privately through
[GitHub security advisories](https://github.com/sevaepsteyn/nersc-status-mcp/security/advisories/new),
not public issues.

## Threat model

nersc-status-mcp reads public status data. It has no credentials and stores no user data. The risks
are misuse of the server itself and untrusted text reaching the model.

| Risk | Mitigation |
|---|---|
| Using the server as an open proxy / SSRF | GET only; base URLs come from configuration, never from tool input; paths must match a per-facility `status`/`meta` allowlist (no `..`, `//`, query strings or encoded characters); redirects are not followed |
| Oversized or hostile upstream responses | Bodies are streamed and refused above 5 MB; non-JSON is rejected; timeouts default to 20 s |
| Hammering the facilities | Per-endpoint cache (60 s), one in-flight request per path, stale data served on failure rather than retrying |
| DNS rebinding against a local HTTP server | HTTP mode binds 127.0.0.1 by default and checks Host/Origin (default allowlist `localhost,127.0.0.1,[::1]`) |
| Spoofed client IPs in logs | `X-Forwarded-*` trusted only from `MCP_FORWARDED_ALLOW_IPS` (default 127.0.0.1) |
| Prompt injection through facility text | Server instructions tell the model to treat titles, notes and descriptions as data; tools are read-only, so injected text cannot cause writes |
| Oversized tool input | String parameters have length limits; numeric parameters are bounded |

## Deployment advice

- Prefer stdio (the client starts the server; nothing listens on the network).
- An HTTP deployment reachable beyond your machine has no authentication of its own; put it behind an
  authenticating proxy.
- Container images run as a non-root user and work with a read-only root filesystem and all
  capabilities dropped (see `deploy/k8s`).
