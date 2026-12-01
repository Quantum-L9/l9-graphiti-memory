<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/CURSOR_INSTANTIATION.md
layer: documentation
owner: memory-control-plane
status: active
version: 2.3.0
updated: 2026-12-01
/L9_META -->

# Cursor Instantiation

This document describes how the memory control plane is instantiated inside Cursor as a **local stdio** MCP server and how each step is proven. The canonical implementation lives in `src/l9_graphite_memory/client_config/` and is governed by [ADR-064](adr/ADR-064-cursor-client-instantiation-and-proof-boundary.md). Ad hoc edits to `~/.cursor/mcp.json` bypass the control plane and are prohibited by repository law; every mutation must flow through the CLI surface described here.

## Scope

Everything here concerns the local stdio entry: Cursor launches the server on the same machine and talks to it over stdin and stdout. That behavior is the same in the 2.5.0 operational release, on `main`, and in the ADR-098 candidate (PR #94), and it is preserved. The target agent transport is Memory 3.0.0, one centrally hosted `MemoryService` reached over authenticated HTTPS MCP (ADR-038); it is not deployed. A Cursor client entry for it is future, consumer-owned work: Cursor-Governance currently seals the agent HTTP path, and Cursor's documentation describes static `headers` and no refresh hook (not verified here) for short-lived credentials (ADR-064, 2026-10-14). The section on the native Streamable HTTP entry below writes the remote client entry (2026-12-01). Nothing in this document verifies or proves a remote HTTP connection, TLS, remote authentication or per-agent remote identity.

## Native Streamable HTTP entry (`--transport http`)

ADR-100 makes the hosted Memory service one OAuth-protected native MCP Streamable HTTP endpoint. The configurator can write the Cursor client entry for it, through the same lifecycle and guarantees below, by passing `--transport http` to any `client cursor` subcommand (`transport="http"` on `managed_server_entry` / `CursorClientConfigurator`):

```json
{
  "type": "http",
  "url": "https://memory.quantumaipartners.com/mcp",
  "auth": {
    "CLIENT_ID": "nj06T2YsyZA1z7om0hoHc8DlmNjaZwz6",
    "scopes": ["memory.read", "memory.write"]
  }
}
```

- **Shape.** This is Cursor's documented static OAuth form for a remote server (cursor.com/docs/mcp, "Static OAuth for remote servers"): an `auth` object with a required `CLIENT_ID`, an optional `CLIENT_SECRET` for confidential clients only, and optional `scopes`. `type: "http"` is the HTTP transport value in Cursor's MCP server config.
- **Values.** `url` is `MEMORY_RESOURCE_IDENTIFIER`, the RFC 8707 resource and Auth0 audience (ADR-100). `CLIENT_ID` is the public `cursor-native` PKCE client and `scopes` is the exact scope set, both as the consumer onboarding contract declares them (Cursor-Governance `ops/config/memory-auth0-onboarding.yaml`).
- **No credential.** The client is public (`token_endpoint_auth_method: none`), so no `CLIENT_SECRET` exists to write. The entry model has no field for `env`, `headers`, a bearer, a token or a secret, and `inspect`/`status` flag any of them found on disk (`managed_entry_has_credential`) as drift that `install` repairs. Receipts record `transport` and `server_url` and never a credential.
- **Authorization is Cursor's.** Cursor runs the PKCE flow against Auth0 and holds the tokens. The package writes configuration only.
- **No proof claim.** `verify` launches nothing for a remote entry and returns `blocked` with the reason. A remote connection, a TLS handshake, an audience-bound token and the remote tool inventory are **not** proven by anything in this package (ADR-064 2026-10-13 amendment, ADR-100).

**Default.** `http` is the managed default (`DEFAULT_TRANSPORT` in `client_config/cursor.py`): ADR-100 keeps no Memory stdio door as a production entry, so `l9-memory client cursor install` with no selector writes the native HTTP entry, and `config/mcp.json.example` shows it. The stdio entry stays an explicit opt-in (`--transport stdio`), and the local probe gates (`scripts/preflight.sh`, `scripts/validate_release.sh`) and the legacy `scripts/write_cursor_config.py` wrapper name it. Receipts always name the transport they acted on.


The lifecycle is exposed as a `client` command group on the `l9-memory` CLI. Every subcommand emits a single JSON receipt on stdout and uses the process exit code as the machine-readable verdict: `0` means the operation succeeded or the target is already in the desired state, `1` means an error was raised, and `2` means the operation was blocked or the probe failed and the receipt explains why.

| Command | Effect | Mutates config |
|---|---|---|
| `l9-memory client cursor inspect` | Reports the target path, digest, managed-entry state, unmanaged keys, and blockers | No |
| `l9-memory client cursor install --dry-run` | Computes the receipt an install would produce without touching disk | No |
| `l9-memory client cursor install` | Atomically installs or repairs the managed `l9-graphite-memory` entry | Yes |
| `l9-memory client cursor verify` | Launches the generated command and proves the full MCP handshake | No |
| `l9-memory client cursor status` | Derives drift state from the config and canonical entry | No |
| `l9-memory client cursor uninstall` | Removes only the managed entry, or restores a digest-verified backup | Yes |

All subcommands accept `--transport {stdio,http}` to select the entry shape, `--path` to target a non-default config file and `--interpreter` to pin the Python executable recorded in the managed entry. `verify` accepts `--timeout` (seconds). `uninstall` accepts `--restore-backup <file>` to restore a previous config after verifying that the backup content matches the digest embedded in its filename.

## Guarantees

The configurator owns exactly one key, `l9-graphite-memory`, inside `mcpServers`. Unrelated servers and unknown top-level keys are preserved byte-for-byte in decoded form. Before any write the target is inspected fail-closed: invalid JSON, a non-object root, a non-object `mcpServers` value, a symlinked target, or a non-regular file blocks the operation with exit code `2` and no partial write. Writes are atomic (temporary sibling file, fsync, `os.replace`), permissioned to `0600`, guarded against concurrent modification by SHA-256 digest re-verification, and preceded by a timestamped, digest-bound backup such as `mcp.json.backup.20260727T163600Z.1288d39e8da6`. Every operation returns a frozen `ClientConfigReceipt` carrying pre/post digests, backup binding, the managed argv, warnings, and the policy version `client-config/v1`.

The managed entry is secret-free by construction. It contains only a `command` (the resolved interpreter) and an `args` array launching `python -m l9_graphite_memory.server --transport stdio`; there is never an `env` block. Credentials are resolved at runtime by the server process from its own environment, per ADR-016.

## Proof of instantiation

`l9-memory client cursor verify` is the only accepted proof that the local stdio memory entry is actually on. With `--path` it reads the managed entry back from that file and launches exactly what the file names (`ProbeReceipt.argv_source = "installed"`, `config_path` set); without `--path` it does the same against the default config when that file already carries the entry, and only a machine with no config at all falls back to the entry the configurator would generate (`argv_source = "generated"`). A file naming a missing, drifted, or symlinked entry therefore yields a `failed` receipt whose reasons say so, never a probe of a hypothetical command. Either way the probe spawns that argv and drives the real line-delimited JSON-RPC handshake — `initialize`, `notifications/initialized`, `tools/list`, and `tools/call memory.health` — over the same stdio channel Cursor uses. The probe succeeds only when the protocol version and server identity are confirmed, all fifteen canonical tools are present, and `memory.health` reports a non-failed status. The resulting `ProbeReceipt` records each step, the tool count, the health status, redacted stderr evidence, and the exit code of the reaped process. A receipt with `"status": "complete"` is the closing evidence of the instantiation loop.

## Typical sequence

```bash
l9-memory client cursor inspect
l9-memory client cursor install --dry-run
l9-memory client cursor install
l9-memory client cursor status
# local stdio entry (opt-in) and its probe:
l9-memory client cursor install --transport stdio
l9-memory client cursor verify --transport stdio --timeout 60
```

After `install` completes, fully restart Cursor (not just the window) so it re-reads `~/.cursor/mcp.json`, then confirm the `l9-graphite-memory` server and its tools appear under Settings → Tools & MCP. The full activation procedure, including hydration checks, governed writes, guard activation, and write-gate enablement, is defined in the activation playbook that ships with the release pack.

## Recovery

Every mutating operation leaves a digest-bound backup beside the config. To roll back the most recent change, pass the backup to `uninstall`:

```bash
l9-memory client cursor uninstall --restore-backup ~/.cursor/mcp.json.backup.<stamp>.<digest12>
```

Restore verifies that the backup's SHA-256 matches the digest fragment in its filename before writing, and the restore itself is atomic. If the backup has been tampered with, the operation raises a `ConfigurationError` and leaves the current config untouched.
