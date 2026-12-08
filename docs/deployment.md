# Deployment

The server is small and needs only outbound HTTPS to `api.nersc.gov` (and `s3m.olcf.ornl.gov` if OLCF
is enabled). Pick one of the options below.

## 1. Local stdio: Claude Desktop or Claude Code (recommended)

The client starts the server as a subprocess. Nothing listens on the network.

From GitHub, with `uvx`:

```sh
claude mcp add nersc-status -- uvx --from git+https://github.com/sevaepsteyn/nersc-status-mcp nersc-status-mcp
```

Claude Desktop uses the same command in `claude_desktop_config.json`; see
[examples/claude_desktop_config.json](../examples/claude_desktop_config.json).

From a local checkout (live edits take effect when the client restarts):

```json
{
  "mcpServers": {
    "nersc-status": {
      "command": "/opt/homebrew/bin/uv",
      "args": ["--directory", "/path/to/nersc-status-mcp", "run", "--frozen", "nersc-status-mcp"],
      "env": {"PYTHONPATH": "/path/to/nersc-status-mcp/src"}
    }
  }
}
```

> **macOS note.** Checkouts under iCloud-synced folders such as `~/Documents` can get the `hidden` file
> flag on the virtualenv's editable-install `.pth` file. Python skips hidden `.pth` files, and the
> server fails with `No module named 'nersc_status_mcp'`. Setting `PYTHONPATH` to `src` (as above)
> avoids that. So does `chflags nohidden .venv/lib/python3.*/site-packages/*.pth`, until the next sync.

Desktop launches servers with a minimal `PATH`, so use absolute paths for `uv`/`uvx`.

## 2. Shared HTTP service

```sh
nersc-status-mcp --http --host 127.0.0.1 --port 8000   # Streamable HTTP at /mcp, health at /healthz
```

- **Host checking** (DNS-rebinding protection) is on by default, and only `localhost`, `127.0.0.1` and
  `[::1]` are accepted. Set `MCP_ALLOWED_HOSTS` to the names clients use, e.g.
  `MCP_ALLOWED_HOSTS=mcp.example.org`.
- **Behind a TLS proxy,** set `MCP_FORWARDED_ALLOW_IPS` to the proxy's address so its `X-Forwarded-*`
  headers are trusted.
- **No inbound authentication.** The data is public, but an open endpoint can still be used to drive
  traffic to the facilities. The cache limits that to about one upstream request per endpoint per
  `NERSC_STATUS_CACHE_TTL`. Beyond your own network, put it behind an authenticating proxy (Cloudflare
  Access, Tailscale, an ingress with OIDC).

Clients:

- **Claude Code:** `claude mcp add --transport http nersc-status https://mcp.example.org/mcp`
- **Claude Desktop, server on a LAN/VPN:** bridge with
  [`mcp-remote`](https://github.com/geelen/mcp-remote):
  `npx -y mcp-remote http://10.0.0.5:8000/mcp --allow-http --transport http-only`
- **claude.ai / Desktop custom connectors:** these are called from Anthropic's cloud and need a public
  HTTPS URL.

## 3. Docker

```sh
docker build -t nersc-status-mcp:0.1.0 .
docker run -d --name nersc-status-mcp --restart unless-stopped \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  -p 127.0.0.1:8000:8000 nersc-status-mcp:0.1.0
```

The image runs as UID 65532 and listens on `0.0.0.0:8000` inside the container. Publish the port on
127.0.0.1 as above, or set `MCP_ALLOWED_HOSTS` to the names clients will use.

## 4. Kubernetes

[deploy/k8s/nersc-status-mcp.yaml](../deploy/k8s/nersc-status-mcp.yaml) creates a `nersc-status`
namespace with:

- A ServiceAccount without a token.
- A one-replica Deployment: non-root, read-only root filesystem, all capabilities dropped,
  `RuntimeDefault` seccomp, probes on `/healthz`.
- A ClusterIP Service.

Edit `MCP_ALLOWED_HOSTS` to match how clients reach it (e.g. the Service DNS name or your ingress host).
Keep one replica: the cache is per pod.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `NERSC_STATUS_FACILITIES` | `nersc,olcf` | Built-in facilities to enable |
| `NERSC_STATUS_IRI` | – | IRI-compatible facilities: `name=https://host/api/v1,other=…` (experimental) |
| `NERSC_STATUS_NERSC_URL` | `https://api.nersc.gov/api/v1.2` | NERSC base URL |
| `NERSC_STATUS_OLCF_URL` | `https://s3m.olcf.ornl.gov/olcf/v1alpha` | OLCF base URL |
| `NERSC_STATUS_CACHE_TTL` | `60` | Seconds to cache each upstream response |
| `NERSC_STATUS_STALE_MAX` | `3600` | Seconds cached data may be served, marked stale, when upstream fails |
| `NERSC_STATUS_TIMEOUT` | `20` | Upstream HTTP timeout, seconds |
| `MCP_ALLOWED_HOSTS` | `localhost,127.0.0.1,[::1]` | HTTP mode: accepted Host headers. `*` disables the check |
| `MCP_FORWARDED_ALLOW_IPS` | `127.0.0.1` | HTTP mode: proxies trusted for `X-Forwarded-*` |

Command-line flags: `--http`, `--host` (default 127.0.0.1), `--port` (default 8000), `--log-level`
(default INFO). Logs go to stderr. Every tool call is logged as `audit tool=… args=…`.
