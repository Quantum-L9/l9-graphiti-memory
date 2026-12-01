<!-- L9_META
l9_schema: 1
repo: Quantum-L9/l9-graphiti-memory
path: docs/campaigns/Memory_Last_Mile_2026-12-01/PROOF_KIT.md
layer: documentation
owner: memory-control-plane
status: active
version: 3.1.0
updated: 2026-12-01
/L9_META -->

# Five-actor Memory proof kit (campaign DONE item 4)

The operator runs this kit **once**, after the single C1 deploy of the final
release (D29), in the same sitting as the 3.2.0 live proof (`PROOF_KIT_3_2_0.md`).
It is not run once per release, and nothing runs before that deploy. Building the
kit ran nothing against production.

**What the kit proves.** Five actors each perform one `memory.write_agent`
into namespace `l9-graphiti-memory` on `https://memory.quantumaipartners.com/mcp`:
`claude-code`, `cursor`, `manus`, `codex` (codex-cli only, D4C) and `gemini`
(gemini-cli). Each write must be admitted with `provenance.source_agent_id`
equal to its own actor. A different actor then reads each record back with
both `memory.get` and `memory.search`.

**Tooling.** The offline helper
[`tools/assurance/memory_five_actor_proof.py`](../../../tools/assurance/memory_five_actor_proof.py)
generates the nonces and payloads. Later it checks the collected evidence and
prints PASS or FAIL per check. It makes no network call and reads no secret.

**What it does not prove.** A `memory.get` or `memory.search` result does not
name its caller. Which actor performed a read is therefore operator-attested:
the operator records it in the read envelope's `reader` and `tool` fields.
A pass grants no authority and admits no release.

## 0. Prepare a run

```bash
cd /path/to/l9-graphiti-memory
RUN=proof-$(date -u +%Y%m%dT%H%M%SZ)
mkdir -p "$RUN"/{writes,reads,logins}
python tools/assurance/memory_five_actor_proof.py plan --out-dir "$RUN" --run-id "${RUN#proof-}"
curl -sS https://memory.quantumaipartners.com/healthz > "$RUN/healthz.json"
```

- `plan.json` holds the following per actor: the nonce (`l9p` + 16 hex), the
  exact `write_arguments`, the `agent_write_build` command, who reads it, and
  the evidence file names. It is never overwritten.
- Each `write_arguments` has this shape:

```json
{
  "namespace": "l9-graphiti-memory",
  "content": "Five-actor proof run <RUN_ID>: actor <actor> wrote nonce <nonce> to namespace l9-graphiti-memory.",
  "memory_class": "observation",
  "tags": ["agent:<actor>", "five-actor-proof", "proof-run:<run_id lowercased>"],
  "idempotency_key": "proof:<RUN_ID>:<actor>:<nonce>"
}
```

- **Building the arguments.** Where a host has a Cursor-Governance checkout and
  the bound `l9-graphite-memory` package, build the arguments on that host. The
  command is
  [`python -m ops.memory.agent_write build`](https://github.com/Quantum-L9/Cursor-Governance/blob/main/ops/memory/agent_write.py),
  taken verbatim from `plan.json` → `actors.<actor>.agent_write_build`, for
  example:

```bash
cd "$HOME/.cursor-governance" && .venv/bin/python -m ops.memory.agent_write build \
  --namespace l9-graphiti-memory --class observation \
  --content "Five-actor proof run <RUN_ID>: actor codex wrote nonce <nonce> to namespace l9-graphiti-memory." \
  --tag five-actor-proof --tag proof-run:<run_id> \
  --idempotency-key proof:<RUN_ID>:codex:<nonce>
```

- **Why build on the host.** The builder derives the author from host markers
  and refuses a different `--agent-id`, so it must run on that actor's own
  host. For `codex` and `gemini` it resolves from `L9_MEMORY_AGENT_ID` only
  when no host marker is present (rule 03). It adds `surface:<id>` when the
  surface is derivable. Pass its `arguments` unchanged.
- **Hosts with no checkout** (claude.ai web, Manus, any host where the build
  refuses): use `write_arguments` from `plan.json` verbatim.
- **The idempotency key is the same either way**, and the validator checks it.

## 1. Clients

Four facts hold for every client:

- **Issuer:** `https://quantum-ai-partners.us.auth0.com/`.
- **Resource and audience:** `https://memory.quantumaipartners.com/mcp`.
- **Scopes:** `memory.read memory.write`.
- **Client type:** PKCE S256, public clients, no secret, no dynamic client
  registration. Source: Cursor-Governance
  [`ops/config/memory-auth0-onboarding.yaml`](https://github.com/Quantum-L9/Cursor-Governance/blob/main/ops/config/memory-auth0-onboarding.yaml).

**Vendor documentation.** Context7 was unauthenticated in the building
session, so vendor facts below come from the official pages cited. Each is
marked UNKNOWN where those pages are silent.

**How login is evidenced.**

- `oauth_pkce_receipt.py` listens on `http://127.0.0.1:<port>/callback`. It
  therefore runs only for a client that registers that exact URI: today that
  is `cursor-native` (8765) and `codex-native` (8788).
- The other three clients use host login evidence (§4.3).
- For every client, an admitted write is also server-side proof of a verified
  token from that client. The server binds the actor from the token's verified
  (subject, client id) pair (ADR-103).

| Client | Actor | Public client id | Registered redirect | PKCE receipt tool |
|---|---|---|---|---|
| `claude-account-connector` | `claude-code` | `vsSOWGaSeq5pYtYC82kTWmNV1AwCYqRJ` | `https://claude.ai/api/mcp/auth_callback` | no → host evidence |
| `cursor-native` | `cursor` | `nj06T2YsyZA1z7om0hoHc8DlmNjaZwz6` | `http://localhost:8787/callback`, `https://www.cursor.com/agents/mcp/oauth/callback`, `cursor://anysphere.cursor-mcp/oauth/callback`, `http://127.0.0.1:8765/callback` | yes, `--redirect-port 8765` |
| `manus-native` | `manus` | `lIY0hERvmh34BZK0veLKtEtZm4qf9Beb` | `https://manus.im/api/webhook/mcp/callback` | no → host evidence |
| `codex-native` | `codex` | `tI2dDg828EDKuPBfM04HkzyQENJobXvq` | `http://127.0.0.1:8788/callback` | yes, `--redirect-port 8788` |
| `gemini-native` | `gemini` | `DZOerXde4V7RP9KMQkeJKEAwN069emRd` | `http://localhost:8789/oauth/callback` | no (host is `localhost` and the path is `/oauth/callback`) → host evidence |

### 1.1 cursor-native (Cursor, native Streamable HTTP entry from #201)

**Install the entry.** Run `l9-memory client cursor install`. Its default
transport is `http` once #201 is merged
([`docs/CURSOR_INSTANTIATION.md`](../../CURSOR_INSTANTIATION.md) on that
branch). The entry it writes into `~/.cursor/mcp.json` is:

```json
{"mcpServers": {"l9-graphite-memory": {"type": "http",
  "url": "https://memory.quantumaipartners.com/mcp",
  "auth": {"CLIENT_ID": "nj06T2YsyZA1z7om0hoHc8DlmNjaZwz6",
           "scopes": ["memory.read", "memory.write"]}}}}
```

The `auth` object (`CLIENT_ID` required, `CLIENT_SECRET` optional, `scopes`
optional) and authorization-code + PKCE are Cursor's documented static OAuth
form.

- **Source:** `cursor.com/docs/mcp`, which now redirects to
  `docs.grok.com/build/agents-window/mcp`. That page still names
  `.cursor/mcp.json`, but whether it remains authoritative for Cursor is
  UNKNOWN.
- **Desktop redirect:** the page names `http://localhost:8787/callback`.
- **`cursor://anysphere.cursor-mcp/oauth/callback`** is not on the current
  page (UNKNOWN). It stays registered.

**Login.**

1. Fully restart Cursor.
2. Open Settings → Tools & MCP and start the server's login.

The exact login control for a hand-configured server is UNKNOWN in the docs:
use the one Cursor shows. Complete the Auth0 login in the browser.

**PKCE receipt.** Run from `$RUN`. The tool confines `--output` to the
directory it is started from.

```bash
cd "$RUN" && python ../tools/assurance/oauth_pkce_receipt.py \
  --issuer https://quantum-ai-partners.us.auth0.com/ \
  --client-id nj06T2YsyZA1z7om0hoHc8DlmNjaZwz6 \
  --memory-url https://memory.quantumaipartners.com \
  --scope "memory.read memory.write" --redirect-port 8765 \
  --output logins/cursor-native.json
```

The tool opens two authorizations:

- one for the Memory resource;
- one for `…/mcp/pkce-receipt-mismatched-resource`, which must be refused or
  yield a token Memory refuses.

Its only flags are `--issuer --client-id --memory-url --output
--redirect-port --scope --mismatched-resource --timeout --no-browser`. Exit 0
means `status: passed`.

**Write and read.** Cursor's tool-name form is UNKNOWN in the docs; the server
advertises `memory.write_agent`, `memory.get` and `memory.search`. Ask the
agent to call `memory.write_agent` with the cursor arguments.

### 1.2 claude-account-connector (claude.ai account connector "L9-Memory")

**Add the connector.** Source:
support.claude.com/en/articles/11175166-getting-started-with-custom-connectors-using-remote-mcp.

1. Pro/Max: Customize → Connectors → **+ Add** → **Add custom connector**.
   Team/Enterprise owners: Organization settings → Connectors → Add → Custom → Web.
2. Name it exactly **`L9-Memory`** (D5).
3. URL: `https://memory.quantumaipartners.com/mcp`.
4. Under **OAuth client** choose **Use your own OAuth client** and enter
   `vsSOWGaSeq5pYtYC82kTWmNV1AwCYqRJ`. Leave the secret empty, since the docs
   say to enter one only "if the server issued a secret".
5. Connect, then complete the Auth0 login.

The redirect is `https://claude.ai/api/mcp/auth_callback`.

**Tool names.**

- **Claude Code CLI:** `mcp__claude_ai_L9-Memory__memory_write_agent`,
  `…__memory_get`, `…__memory_search`. Claude Code docs
  (code.claude.com/docs/en/mcp) state that claude.ai connectors are available
  in Claude Code. They give the prefix form `claude_ai_<Name>`, where spaces
  and punctuation other than `-` become `_`. The full string is derived from
  that rule and pinned in Cursor-Governance
  [`settings.template.json`](https://github.com/Quantum-L9/Cursor-Governance/blob/main/environment/agents/adapters/claude-code/settings.template.json)
  (#1278).
- **Cloud / claude.ai:** `mcp__L9-Memory__memory_write_agent`.
- Live names are confirmed at proof time (D5). Record the name the host shows
  in the envelope's `tool` field.

**Login evidence.** No loopback redirect is registered, so use host evidence
(§4.3). Record "Connected" in Customize → Connectors, and the tool list
`/mcp` shows in Claude Code.

**Building the arguments.** In a Claude Code session with Cursor-Governance,
run the `agent_write build` command from `plan.json`; its identity derives to
`claude-code`.

### 1.3 manus-native (Manus custom MCP connector)

**Add the connector.** Source: manus.im/docs/integrations/custom-mcp.md.

1. Go to Settings → Integrations → Custom MCP Servers → **Add Server**.
2. Enter the server name and the server URL
   `https://memory.quantumaipartners.com/mcp`.

**What is UNKNOWN.** The page documents only "API key, Bearer token, or other
credentials". It does not document any of the following:

- an OAuth flow;
- a static client-id field;
- a callback.

**Recorded configuration.** The onboarding ledger records that the
`manus-native` client logs in and its registered callback. This is an operator
observation, not vendor documentation:

- the login succeeds as Auth0 app type `spa`;
- the callback is `https://manus.im/api/webhook/mcp/callback`;
- the grant subject type is `user`.

If Manus asks for a client id, use `lIY0hERvmh34BZK0veLKtEtZm4qf9Beb`.

**Login evidence.** Use host evidence (§4.3): the connection test passing and
the tool list Manus pulls.

**Write and read.** Tool-name form is UNKNOWN. Paste the `write_arguments`
from `plan.json` verbatim into the instruction.

### 1.4 codex-native (Codex CLI, `~/.codex/config.toml`)

Sources:

- learn.chatgpt.com/docs/extend/mcp?surface=cli, which
  developers.openai.com/codex/mcp redirects to;
- `codex-rs/core/config.schema.json` in openai/codex.

**Config.**

```toml
[mcp_servers.l9-memory]
url = "https://memory.quantumaipartners.com/mcp"
scopes = ["memory.read", "memory.write"]
oauth_resource = "https://memory.quantumaipartners.com/mcp"   # in the schema, undescribed: semantics UNKNOWN

[mcp_servers.l9-memory.oauth]
client_id = "tI2dDg828EDKuPBfM04HkzyQENJobXvq"
callback_port = 8788
callback_url = "http://127.0.0.1:8788/callback"
```

- `oauth.client_id`, `oauth.callback_port` and `oauth.callback_url` are
  documented.
- `callback_port` takes precedence over the global `mcp_oauth_callback_port`.
- The equivalent command is
  `codex mcp add l9-memory --url https://memory.quantumaipartners.com/mcp --oauth-client-id tI2dDg828EDKuPBfM04HkzyQENJobXvq`,
  then add `callback_port` and `callback_url`.

**Login.**

1. Run `codex mcp login l9-memory --scopes memory.read,memory.write`.
2. Check with `codex mcp list` or `/mcp` in the TUI.

Tokens are stored according to `mcp_oauth_credentials_store`: `auto` (keyring,
else `CODEX_HOME/.credentials.json`).

**PKCE receipt.** Run the §1.1 command with
`--client-id tI2dDg828EDKuPBfM04HkzyQENJobXvq --redirect-port 8788 --output logins/codex-native.json`.
Codex must not be listening on 8788 at the same time.

**Write and read.**

- Tool-name form is UNKNOWN in the docs.
- Build with `L9_MEMORY_AGENT_ID=codex` in a shell with no Claude or Cursor
  host markers.
- Scope is codex-cli only; codex-cloud is a recorded limitation (D4C).

### 1.5 gemini-native (Gemini CLI, `settings.json`)

Source: google-gemini/gemini-cli `docs/tools/mcp-server.md`.

**Config.**

```json
{"mcpServers": {"l9memory": {
  "httpUrl": "https://memory.quantumaipartners.com/mcp",
  "oauth": {
    "enabled": true,
    "clientId": "DZOerXde4V7RP9KMQkeJKEAwN069emRd",
    "authorizationUrl": "<authorization_endpoint>",
    "tokenUrl": "<token_endpoint>",
    "scopes": ["memory.read", "memory.write"],
    "redirectUri": "http://localhost:8789/oauth/callback",
    "audiences": ["https://memory.quantumaipartners.com/mcp"]
  }}}}
```

- **Server name.** Use a server name with no `_`: the docs warn the policy
  parser splits on the first `_` after `mcp_`.
- **Endpoints.** Take `<authorization_endpoint>` and `<token_endpoint>`
  verbatim from
  `curl -sS https://quantum-ai-partners.us.auth0.com/.well-known/openid-configuration`.
- **Documented keys.** `httpUrl` (streamable HTTP), `oauth.enabled`,
  `clientId`, `authorizationUrl`, `tokenUrl`, `scopes`, `redirectUri` and
  `audiences` are all documented.
- **UNKNOWN.** Whether `audiences` reaches Auth0 as the `audience` or
  `resource` parameter. If the token lacks the Memory audience, the write is
  refused and the proof fails visibly.
- **Redirect URI.** Without `redirectUri` the port is random, so it must be
  set.

**Login.** Run `/mcp auth l9memory`. Tokens are stored in
`~/.gemini/mcp-oauth-tokens.json`.

**Tool names.** The documented form is `mcp_{serverName}_{toolName}`, which
gives `mcp_l9memory_memory.write_agent`. Whether the CLI rewrites the `.` is
UNKNOWN. Record what it shows.

**Login evidence.** Use host evidence (§4.3), because the registered redirect
is not the receipt tool's `127.0.0.1…/callback`.

**Building the arguments.** Build with `L9_MEMORY_AGENT_ID=gemini`.

## 2. Write, then cross-read

**Write.** Each actor calls `memory.write_agent` with its arguments. Save the
tool result as `writes/<actor>.json` in this write envelope:

```json
{"schema": "l9.memory.five-actor-proof-write/v1", "actor": "<actor>",
 "tool": "<tool name as the host showed it>",
 "arguments": { …the arguments passed… },
 "result": { …the memory.write_agent result, verbatim… }}
```

**Read matrix.** Each actor reads the previous actor in the ring, so every
record is read once and never by its author:

| Reader | Reads the record written by |
|---|---|
| claude-code | gemini |
| cursor | claude-code |
| manus | cursor |
| codex | manus |
| gemini | codex |

**Read.** The reader makes two calls against the author's record:

- `memory.get {"record_id": "<author's result.record_id>"}`;
- `memory.search {"query": "<author's nonce>", "namespaces": ["l9-graphiti-memory"]}`.

Save each call as `reads/<reader>-get-<author>.json` or
`reads/<reader>-search-<author>.json` in this read envelope:

```json
{"schema": "l9.memory.five-actor-proof-read/v1", "reader": "<reader>",
 "tool": "<tool name as the host showed it>",
 "arguments": { … }, "result": { …verbatim… }}
```

**Validate.**

```bash
python tools/assurance/memory_five_actor_proof.py validate --plan "$RUN/plan.json" --evidence "$RUN" \
  --expected-version <version of the deployed final release>
```

It prints PASS or FAIL for each of 22 checks: plan, healthz, 5 writes,
10 cross-reads and 5 logins. It then prints `PASS five-actor proof` and exits
0 only if all of them pass. `--json` emits a summary.

## 3. Expected receipt fields (what `validate` checks)

| Evidence | Field | Expected |
|---|---|---|
| `healthz.json` | `package_version` | the deployed final release (`--expected-version`; default `3.1.0`) |
| | `status` | `complete` |
| write `result` (WriteReceipt) | `status` | `admitted` (not a dry run: no `dry_run` warning) |
| | `namespace` | `l9-graphiti-memory` |
| | `record_id` | a UUID |
| | `idempotency_key` | the planned `proof:<RUN_ID>:<actor>:<nonce>` |
| | `idempotency_key_supplied` | `true` |
| | `authorization.allowed` | `true` |
| | `authorization.namespace` | `l9-graphiti-memory` |
| get `result` | `found` | `true` |
| | `record.record_id` | the write's `record_id` |
| | `record.normalized_digest` | the write's `normalized_digest` |
| | `record.provenance.source_agent_id` | the **author** actor |
| | `record.provenance.tool` | `memory.write_agent` |
| | `record.content` | contains the nonce |
| | `record.namespace` | `l9-graphiti-memory` |
| | `record.state` | `active` |
| | any `agent:` tag | names only the author |
| search `result` (SearchReceipt) | `status` | `complete` |
| | `query` | the nonce |
| | `namespaces_authorized` | contains `l9-graphiti-memory` |
| | hits | one hit whose `record` passes the same record checks |
| PKCE login | `schema` | `l9.memory.oauth-pkce-receipt/v1` |
| | `status` | `passed`, with empty `failed_checks` |
| | `subject.resource` | the Memory resource |
| | `subject.client_id_sha256` | that client's id |
| | `receipt_sha256` | present |
| host login (§4.3) | `connected` | `true` |
| | `client_id_sha256` | that client's id |
| | `resource` | the Memory resource |
| | `tools_listed` | includes a `…write_agent` tool |
| | `observed_at`, `observation` | present |

## 4. Evidence checklist

1. `plan.json`, generated once before any write.
2. `healthz.json`, taken from the public `/healthz` during the run.
3. `writes/` holds 5 files, one per actor.
4. `reads/` holds 10 files, a get and a search for each reader → author pair in
   the matrix.
5. `logins/` holds 5 files:
   - `cursor-native` and `codex-native`: a PKCE receipt;
   - `claude-account-connector`, `manus-native` and `gemini-native`: host
     login evidence in this format:

```json
{"schema": "l9.memory.host-login-evidence/v1", "client": "<client key>",
 "client_id_sha256": "sha256:<sha256 hex of the public client id>",
 "resource": "https://memory.quantumaipartners.com/mcp", "connected": true,
 "tools_listed": ["<tool names the host lists>"],
 "observed_at": "<UTC ISO-8601>", "observation": "<what the host showed, one line>"}
```

   Compute the digest with
   `python -c 'import hashlib,sys;print("sha256:"+hashlib.sha256(sys.argv[1].encode()).hexdigest())' <id>`.
6. The `validate` output, saved beside the evidence. Commit no token, code,
   verifier or secret: the receipts hold digests only, and envelopes hold
   tool results only.
