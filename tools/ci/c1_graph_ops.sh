#!/usr/bin/env bash
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tools/ci/c1_graph_ops.sh
#   layer: ci
#   owner: memory-control-plane
#   status: active
#   version: 3.4.1
#   updated: 2026-12-03
#
# C1 operations for the GRAPH-ON production closure, run only by
# .github/workflows/c1-graph-ops.yml, which is out of service since 2026-12-23
# because this repository has no runner on the rebuilt server (RUNBOOK.md, "The
# graph after the rebuild"). It configures and tests the host; it never copies
# repository code onto the host and never patches a running release.
#
# Whatever runs it next has to change one thing: neo4j_auth_env reads the Neo4j
# password from the container's environment, and the container l9-deploy creates
# does not have it there. The password is L9_MEMORY_GRAPH_NEO4J_PASSWORD.
#
# Operations (first argument):
#   inventory           read-only facts: identity, containers, network, Neo4j/GDS,
#                       /srv/l9 permissions, the running release. Prints no secret.
#   fix-backup-dir      create /srv/l9/backups/l9-graphiti-memory (actions:l9deploy,
#                       2770), and /srv/l9/backups only if it is absent, so
#                       l9-deploy's backup step (run as `actions`) can write this
#                       project's backups. Nothing that exists is re-owned.
#   build-graphiti-mcp  docker build the patched Graphiti MCP server from the
#                       build context the hosted `source` job verified (no
#                       registry; only docker on this host).
#   provision-graphiti-mcp
#                       (re)create l9-graphiti-mcp on l9-runtime from the
#                       locally built image and tools/graphiti-mcp-server/
#                       config.yaml. No published port. Neo4j credentials are read
#                       from the Neo4j container's own NEO4J_AUTH on the host;
#                       provider keys arrive in DEEPSEEK_API_KEY / OPENAI_API_KEY.
#   verify-graphiti-mcp handshake, tool list and Host-header acceptance from
#                       inside l9-runtime.
#   g34d-live           the G34-D live HTTP suite (QUALIFICATION.md) from a
#                       throwaway container on l9-runtime.
#   restart-graphiti-mcp / stop-graphiti-mcp / start-graphiti-mcp
#                       the restart procedure's server control.
#
# Secrets are never printed. Environment variable NAMES may be printed; values never.
set -euo pipefail

NEO4J_CONTAINER="${NEO4J_CONTAINER:-l9-graphiti-memory-neo4j}"
APP_CONTAINER="${APP_CONTAINER:-l9-graphiti-memory-app-1}"
GRAPHITI_CONTAINER="${GRAPHITI_CONTAINER:-l9-graphiti-mcp}"
GRAPHITI_MCP_IMAGE="${GRAPHITI_MCP_IMAGE:-l9-graphiti-mcp:0.30.2-l9.1}"
PROJECT="${PROJECT:-l9-graphiti-memory}"
NETWORK="${NETWORK:-l9-runtime}"

ENVFILE=""
trap 'if [[ -n "$ENVFILE" ]]; then rm -f -- "$ENVFILE"; fi' EXIT

section() { printf '\n=== %s ===\n' "$1"; }

env_names() {
  # Names only, never values.
  docker inspect --type container "$1" \
    --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/=.*//p' | sort
}

neo4j_query() {
  # The password stays inside the Neo4j container: cypher-shell reads it from
  # the container's own NEO4J_AUTH, and this script never sees it.
  docker exec "$NEO4J_CONTAINER" sh -c \
    'cypher-shell -a bolt://localhost:7687 -u "${NEO4J_AUTH%%/*}" -p "${NEO4J_AUTH#*/}" --format plain "$1"' \
    sh "$1"
}

op_inventory() {
  section "runner identity"
  id
  uname -srm
  docker version --format 'docker server {{.Server.Version}}'

  section "containers"
  docker ps -a --format '{{.Names}}\t{{.Image}}\t{{.Status}}\t{{.Ports}}' | sort

  section "network $NETWORK members"
  docker network inspect "$NETWORK" --format '{{range .Containers}}{{println .Name}}{{end}}' | sort

  section "neo4j container"
  if docker inspect --type container "$NEO4J_CONTAINER" >/dev/null 2>&1; then
    docker inspect --type container "$NEO4J_CONTAINER" \
      --format 'image={{.Config.Image}} image_id={{.Image}} restart={{.HostConfig.RestartPolicy.Name}} ports={{json .NetworkSettings.Ports}}'
    docker inspect --type container "$NEO4J_CONTAINER" --format '{{range $k,$v := .NetworkSettings.Networks}}network={{$k}} aliases={{json $v.Aliases}}{{println}}{{end}}'
    echo "env names:"; env_names "$NEO4J_CONTAINER" | sed 's/^/  /'
    neo4j_query 'CALL dbms.components() YIELD name, versions, edition RETURN name, versions, edition' || echo "components query failed"
    neo4j_query 'RETURN gds.version() AS gds' || echo "gds query failed"
    neo4j_query 'MATCH (n) RETURN count(n) AS nodes' || echo "node count failed"
    neo4j_query 'MATCH ()-[r]->() RETURN count(r) AS relationships' || echo "relationship count failed"
    neo4j_query 'SHOW INDEXES YIELD name, type, labelsOrTypes, properties RETURN name, type, labelsOrTypes, properties' || echo "index listing failed"
  else
    echo "absent: $NEO4J_CONTAINER"
  fi

  section "graphiti mcp container"
  if docker inspect --type container "$GRAPHITI_CONTAINER" >/dev/null 2>&1; then
    docker inspect --type container "$GRAPHITI_CONTAINER" --format 'image={{.Config.Image}} image_id={{.Image}} status={{.State.Status}}'
    echo "env names:"; env_names "$GRAPHITI_CONTAINER" | sed 's/^/  /'
  else
    echo "absent: $GRAPHITI_CONTAINER"
  fi

  section "release container"
  if docker inspect --type container "$APP_CONTAINER" >/dev/null 2>&1; then
    docker inspect --type container "$APP_CONTAINER" \
      --format 'image={{.Config.Image}} image_id={{.Image}} status={{.State.Status}} started={{.State.StartedAt}}'
    echo "env names:"; env_names "$APP_CONTAINER" | sed 's/^/  /'
    docker exec "$APP_CONTAINER" l9-memory --version 2>/dev/null || true
  else
    echo "absent: $APP_CONTAINER"
  fi

  section "/srv/l9 layout"
  ls -ld /srv/l9 /srv/l9/* 2>&1 || true
  ls -l /srv/l9/projects 2>&1 || true
  getent group l9deploy || echo "group l9deploy absent"
  id actions 2>&1 || true
}

op_fix_backup_dir() {
  # The runner user is in the docker group but is not root, and C1 is not
  # SSH-reachable from the caller. A one-shot root container that reuses the
  # local Neo4j image (already on the host, so nothing is pulled) and mounts
  # only /srv/l9 creates the directory with the ownership l9-deploy's base role
  # intends, plus group write and setgid, so `actions` (group l9deploy) can
  # create per-project subdirectories.
  local gid image
  gid="$(getent group l9deploy | cut -d: -f3)"
  [[ -n "$gid" ]] || { echo "group l9deploy absent on host; refusing" >&2; exit 1; }
  image="$(docker inspect --type container "$NEO4J_CONTAINER" --format '{{.Image}}')"
  echo "before:"; ls -ld /srv/l9 /srv/l9/backups "/srv/l9/backups/$PROJECT" 2>&1 || true
  # Memory-scoped: an existing /srv/l9/backups (possibly holding other
  # projects' backups) is never re-owned or re-moded; only this project's
  # subdirectory is created. /srv/l9 itself is never touched.
  local uid
  uid="$(id -u actions)"
  docker run --rm --user 0 --network none --entrypoint sh -v /srv/l9:/srv/l9 "$image" -c "
    set -eu
    if [ ! -e /srv/l9/backups ]; then install -d -o 0 -g $gid -m 2770 /srv/l9/backups; fi
    if [ ! -e /srv/l9/backups/$PROJECT ]; then install -d -o $uid -g $gid -m 2770 /srv/l9/backups/$PROJECT; fi
  "
  echo "after:"; ls -ld /srv/l9 /srv/l9/backups "/srv/l9/backups/$PROJECT"
}

require_image() {
  # The image is built on this host by build-graphiti-mcp (no registry). Its
  # identity is the local image id plus the patch label, both printed.
  docker image inspect "$GRAPHITI_MCP_IMAGE" >/dev/null 2>&1 || {
    echo "$GRAPHITI_MCP_IMAGE is not on this host; run build-graphiti-mcp first" >&2
    exit 1
  }
  docker image inspect --format \
    'image={{.Id}} patch={{index .Config.Labels "io.l9.graphiti-mcp.patch-sha256"}} upstream={{index .Config.Labels "io.l9.graphiti-mcp.upstream"}}' \
    "$GRAPHITI_MCP_IMAGE"
}

op_build_graphiti_mcp() {
  # graphiti-mcp-context.tar is the patched upstream build context the hosted
  # `source` job prepared and verified, downloaded into this job's workspace.
  local here
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
  bash "$here/tools/graphiti-mcp-server/build.sh" image "$here/graphiti-mcp-context.tar" "$GRAPHITI_MCP_IMAGE"
}

neo4j_auth_env() {
  # Write NEO4J_* for the Graphiti container into the 0600 file "$1", taken from
  # the Neo4j container's own NEO4J_AUTH. Nothing is echoed.
  local auth
  auth="$(docker inspect --type container "$NEO4J_CONTAINER" \
    --format '{{range .Config.Env}}{{println .}}{{end}}' | sed -n 's/^NEO4J_AUTH=//p')"
  [[ "$auth" == */* ]] || { echo "NEO4J_AUTH not found on $NEO4J_CONTAINER" >&2; exit 1; }
  {
    printf 'NEO4J_URI=bolt://%s:7687\n' "$NEO4J_CONTAINER"
    printf 'NEO4J_USER=%s\n' "${auth%%/*}"
    printf 'NEO4J_PASSWORD=%s\n' "${auth#*/}"
    printf 'NEO4J_DATABASE=%s\n' "${NEO4J_DATABASE:-neo4j}"
  } >> "$1"
}

op_provision_graphiti_mcp() {
  require_image
  : "${DEEPSEEK_API_KEY:?DEEPSEEK_API_KEY is required}" "${OPENAI_API_KEY:?OPENAI_API_KEY is required}"
  local here
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
  # The configuration lives in a named volume so the container survives
  # restarts without depending on this job's workspace.
  docker volume create l9-graphiti-mcp-config >/dev/null
  docker run --rm --network none --user 0 --entrypoint sh \
    -v l9-graphiti-mcp-config:/c -v "$here/tools/graphiti-mcp-server:/s:ro" \
    "$GRAPHITI_MCP_IMAGE" -c 'cp /s/config.yaml /c/config.yaml && chmod 0444 /c/config.yaml'
  ENVFILE="$(mktemp)"; chmod 0600 "$ENVFILE"; envfile="$ENVFILE"
  {
    printf 'DEEPSEEK_API_KEY=%s\n' "$DEEPSEEK_API_KEY"
    printf 'OPENAI_API_KEY=%s\n' "$OPENAI_API_KEY"
    printf 'MCP_ALLOWED_HOSTS=%s:*\n' "$GRAPHITI_CONTAINER"
    printf 'SEMAPHORE_LIMIT=10\n'
  } > "$envfile"
  neo4j_auth_env "$envfile"
  if docker inspect --type container "$GRAPHITI_CONTAINER" >/dev/null 2>&1; then
    echo "replacing existing $GRAPHITI_CONTAINER"
    docker rm -f "$GRAPHITI_CONTAINER" >/dev/null
  fi
  docker run -d --name "$GRAPHITI_CONTAINER" --hostname "$GRAPHITI_CONTAINER" \
    --network "$NETWORK" --network-alias "$GRAPHITI_CONTAINER" \
    --restart unless-stopped --security-opt no-new-privileges \
    -v l9-graphiti-mcp-config:/app/mcp/config:ro \
    --env-file "$envfile" \
    --health-cmd 'curl -fsS http://localhost:8000/health || exit 1' \
    --health-interval 10s --health-timeout 5s --health-start-period 30s --health-retries 3 \
    "$GRAPHITI_MCP_IMAGE" >/dev/null
  for _ in $(seq 1 30); do
    state="$(docker inspect --format '{{.State.Health.Status}}' "$GRAPHITI_CONTAINER")"
    [[ "$state" == healthy ]] && break
    sleep 5
  done
  docker inspect --format 'image={{.Config.Image}} image_id={{.Image}} health={{.State.Health.Status}} ports={{json .NetworkSettings.Ports}}' "$GRAPHITI_CONTAINER"
  docker run --rm --network none --entrypoint cat "$GRAPHITI_MCP_IMAGE" /app/mcp/.graphiti-core-version
  [[ "$state" == healthy ]] || { docker logs --tail 80 "$GRAPHITI_CONTAINER" 2>&1; exit 1; }
}

op_verify_graphiti_mcp() {
  # From inside l9-runtime, as Memory calls it: initialize, then tools/list.
  local image
  image="$(docker inspect --type container "$GRAPHITI_CONTAINER" --format '{{.Config.Image}}')"
  # -i: the check is fed on stdin; without it python reads nothing and exits 0.
  local out
  out="$(docker run --rm -i --network "$NETWORK" --entrypoint /app/mcp/.venv/bin/python "$image" - "$GRAPHITI_CONTAINER" <<'PY'
import json, sys, urllib.request
host = sys.argv[1]
url = f"http://{host}:8000/mcp"
hdr = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
def call(body, sid=None):
    h = dict(hdr)
    if sid:
        h["Mcp-Session-Id"] = sid
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read().decode()
        sid = r.headers.get("Mcp-Session-Id") or sid
    data = [l[5:].strip() for l in raw.splitlines() if l.startswith("data:")]
    return (json.loads(data[-1]) if data else (json.loads(raw) if raw.strip() else None)), sid
init, sid = call({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
    "protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "c1-graph-ops", "version": "1"}}})
print("serverInfo:", json.dumps(init["result"]["serverInfo"]))
call({"jsonrpc": "2.0", "method": "notifications/initialized"}, sid)
tools, _ = call({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, sid)
names = sorted(t["name"] for t in tools["result"]["tools"])
print("tools:", ", ".join(names))
required = {"add_memory", "get_episodes", "search_memory_facts", "search_nodes", "delete_episode"}
missing = required - set(names)
if missing:
    raise SystemExit(f"missing required tools: {sorted(missing)}")
print("verify: PASS")
PY
)"
  printf '%s\n' "$out"
  # Fail closed: an empty or partial run is not a pass.
  grep -qx "verify: PASS" <<<"$out"
}

op_g34d_live() {
  # Runs the repository's own G34-D suite from throwaway containers. The suite
  # writes only unique namespace-scoped records and retires them
  # (QUALIFICATION.md). The checkout is mounted read-only; the working copy
  # lives in a run-scoped Docker volume that is removed afterwards, so nothing
  # is left on the host.
  #
  # Two phases, because containers on l9-runtime cannot reach the public
  # internet for package downloads (run 47160207182: github.com connect timed
  # out) while the host network can: the environment is prepared on the host
  # network, then the suite runs on l9-runtime, where the Graphiti server and
  # Neo4j names resolve.
  local here image work
  here="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
  image="$(docker inspect --type container "$GRAPHITI_CONTAINER" --format '{{.Config.Image}}')"
  work="l9-g34d-work-${GITHUB_RUN_ID:-local}"
  docker volume create "$work" >/dev/null
  trap 'docker volume rm -f "'"$work"'" >/dev/null 2>&1 || true; if [[ -n "$ENVFILE" ]]; then rm -f -- "$ENVFILE"; fi' EXIT
  ENVFILE="$(mktemp)"; chmod 0600 "$ENVFILE"; envfile="$ENVFILE"
  printf 'L9_QUAL_GRAPHITI_MCP_URL=http://%s:8000\n' "$GRAPHITI_CONTAINER" > "$envfile"
  printf 'L9_QUAL_MCP_SDK_VERSION=%s\n' "${L9_QUAL_MCP_SDK_VERSION:-1.27.2}" >> "$envfile"
  neo4j_auth_env "$envfile"
  sed -i 's/^NEO4J_/L9_QUAL_NEO4J_/' "$envfile"
  # Phase 1 (host network, no secrets): copy the checkout and build the
  # locked environment with the repository's pinned Python.
  docker run --rm --network host -v "$here:/src:ro" -v "$work:/w" -w /w --entrypoint sh "$image" -c '
      set -eu
      cp -a /src/. /w/
      export UV_PYTHON_DOWNLOADS=automatic UV_PYTHON_INSTALL_DIR=/w/.uv-python UV_CACHE_DIR=/w/.uv-cache
      uv sync --frozen --no-install-project --no-build --extra dev --group qualification -q
    '
  # Phase 2 (l9-runtime): the suite against the deployed server and substrate.
  docker run --rm --network "$NETWORK" --env-file "$envfile" -v "$work:/w" -w /w --entrypoint sh "$image" -c '
      set -eu
      PYTHONPATH=src:. .venv/bin/python -m pytest -rs -p no:cacheprovider \
        --junitxml=/w/g34d.xml tests/qualification/test_graphiti_mcp_http_live.py
      .venv/bin/python - <<PY
import xml.etree.ElementTree as ET
s = sum(int(x.get("skipped", 0)) for x in ET.parse("/w/g34d.xml").getroot().iter("testsuite"))
if s:
    raise SystemExit(f"{s} G34-D test(s) skipped")
print("no G34-D test skipped")
PY
    '
}

op_diagnose_graphiti_mcp() {
  # Read-only. The server's recent log (secrets are never logged by it; the
  # tail is filtered for key-shaped strings anyway) and HTTPS reachability from
  # l9-runtime to the provider hosts the qualified stack uses, with the Auth0
  # issuer the Memory carrier already reaches as the control.
  local image
  image="$(docker inspect --type container "$GRAPHITI_CONTAINER" --format '{{.Config.Image}}')"
  section "graphiti mcp state"
  docker inspect --format 'status={{.State.Status}} health={{.State.Health.Status}} restarts={{.RestartCount}} started={{.State.StartedAt}}' "$GRAPHITI_CONTAINER"
  section "graphiti mcp log (last 150 lines)"
  docker logs --tail 150 "$GRAPHITI_CONTAINER" 2>&1 | sed -E 's/(sk-|Bearer )[A-Za-z0-9_\-]{8,}/\1<redacted>/g'
  section "egress from $NETWORK"
  local host
  for host in api.deepseek.com api.openai.com quantum-ai-partners.us.auth0.com github.com pypi.org; do
    docker run --rm --network "$NETWORK" --entrypoint sh "$image" -c \
      "curl -sS -o /dev/null -w '$host %{http_code} %{time_total}s\n' --max-time 15 https://$host/ 2>&1 || echo '$host unreachable'"
  done
  section "egress from host network (control)"
  for host in api.deepseek.com api.openai.com; do
    docker run --rm --network host --entrypoint sh "$image" -c \
      "curl -sS -o /dev/null -w '$host %{http_code} %{time_total}s\n' --max-time 15 https://$host/ 2>&1 || echo '$host unreachable'"
  done
  section "network $NETWORK"
  docker network inspect "$NETWORK" --format 'driver={{.Driver}} internal={{.Internal}} ipv6={{.EnableIPv6}} subnet={{range .IPAM.Config}}{{.Subnet}} {{end}}'
}

op_inspect_egress_policy() {
  # Read-only: the host's forwarding policy and Docker's egress rules, read in a
  # throwaway host-network container that only lists rules (iptables -S /
  # nft list) and the ufw configuration files (mounted read-only). Changes
  # nothing.
  local image
  image="$(docker inspect --type container "$GRAPHITI_CONTAINER" --format '{{.Config.Image}}')"
  section "ufw configuration (read-only)"
  docker run --rm --network none -v /etc/ufw:/u:ro -v /etc/default:/d:ro --entrypoint sh "$image" -c \
    'grep -E "^(ENABLED|DEFAULT_FORWARD_POLICY|DEFAULT_INPUT_POLICY|DEFAULT_OUTPUT_POLICY|IPV6)=" /u/ufw.conf /d/ufw 2>/dev/null; ls /u 2>/dev/null | head -20' || true
  section "sysctl forwarding"
  cat /proc/sys/net/ipv4/ip_forward
  section "firewall rules (read-only listing)"
  docker run --rm --network host --cap-add NET_ADMIN --entrypoint sh "$image" -c '
      set -e
      if ! command -v iptables >/dev/null 2>&1; then
        apt-get update -qq >/dev/null 2>&1 && apt-get install -y -qq iptables >/dev/null 2>&1 || true
      fi
      for t in filter nat; do echo "--- iptables -t $t -S"; iptables -t "$t" -S 2>&1 | grep -E "FORWARD|DOCKER|ufw-before-forward|ufw-user-forward|POSTROUTING|MASQUERADE|policy|^-P" | head -80; done
      apt-get install -y -qq nftables >/dev/null 2>&1 || true
      echo "--- iptables-legacy (filter FORWARD/DOCKER-USER)"; iptables-legacy -S FORWARD 2>&1 | head -20; iptables-legacy -S DOCKER-USER 2>&1 | head -20
      echo "--- nft tables"; nft list tables 2>&1
      echo "--- nft forward hooks and drops"; nft list ruleset 2>&1 | grep -nE "table |chain |hook forward|policy drop|drop|reject|172\.20|br-64a8" | grep -v "^\s*$" | head -80
    ' || true
}

runtime_bridge() {
  # The kernel bridge behind the l9-runtime Docker network: its explicit
  # com.docker.network.bridge.name option, else Docker's default br-<id12>.
  local name id
  name="$(docker network inspect "$NETWORK" --format '{{index .Options "com.docker.network.bridge.name"}}')"
  if [[ -z "$name" || "$name" == "<no value>" ]]; then
    id="$(docker network inspect "$NETWORK" --format '{{.Id}}')"
    name="br-${id:0:12}"
  fi
  printf '%s' "$name"
}

op_allow_runtime_egress() {
  # l9-deploy's host_firewall installs `table inet l9_filter` whose forward
  # chain is policy drop with only established/related accepted. That drops
  # every connection a container on l9-runtime opens to the internet: Memory
  # cannot fetch the Auth0 signing keys ("issuer signing keys are unavailable")
  # and Graphiti cannot reach its model providers.
  #
  # This adds exactly one rule to that chain, accepting forwarded packets that
  # ENTER from the l9-runtime bridge (traffic its containers originate). Other
  # bridges, inbound forwarding to containers, Docker's own isolation chains
  # and the input/output chains are untouched. Idempotent: the rule carries a
  # comment and is added only when absent.
  local bridge image
  bridge="$(runtime_bridge)"
  [[ "$bridge" =~ ^br-[0-9a-f]{12}$|^[A-Za-z0-9_.-]{1,15}$ ]] || { echo "unexpected bridge name '$bridge'" >&2; exit 1; }
  image="$(docker inspect --type container "$GRAPHITI_CONTAINER" --format '{{.Config.Image}}')"
  echo "l9-runtime bridge: $bridge"
  docker run --rm --network host --cap-add NET_ADMIN --entrypoint sh -e BRIDGE="$bridge" "$image" -c '
      set -eu
      command -v nft >/dev/null 2>&1 || { apt-get update -qq >/dev/null 2>&1; apt-get install -y -qq nftables >/dev/null 2>&1; }
      nft list chain inet l9_filter forward >/dev/null
      if nft list chain inet l9_filter forward | grep -q "comment \"l9-runtime-egress\""; then
        echo "rule already present"
      else
        nft insert rule inet l9_filter forward iifname "$BRIDGE" accept comment "\"l9-runtime-egress\""
        echo "rule added"
      fi
      echo "--- inet l9_filter forward"
      nft list chain inet l9_filter forward
    '
  section "egress from $NETWORK after"
  local host
  for host in quantum-ai-partners.us.auth0.com api.deepseek.com api.openai.com; do
    docker run --rm --network "$NETWORK" --entrypoint sh "$image" -c \
      "curl -sS -o /dev/null -w '$host %{http_code} %{time_total}s\n' --max-time 15 https://$host/ 2>&1 || echo '$host unreachable'"
  done
}

case "${1:-}" in
  inventory) op_inventory ;;
  fix-backup-dir) op_fix_backup_dir ;;
  build-graphiti-mcp) op_build_graphiti_mcp ;;
  provision-graphiti-mcp) op_provision_graphiti_mcp ;;
  verify-graphiti-mcp) op_verify_graphiti_mcp ;;
  diagnose-graphiti-mcp) op_diagnose_graphiti_mcp ;;
  inspect-egress-policy) op_inspect_egress_policy ;;
  allow-runtime-egress) op_allow_runtime_egress ;;
  g34d-live) op_g34d_live ;;
  stop-graphiti-mcp) docker stop "$GRAPHITI_CONTAINER" ;;
  start-graphiti-mcp) docker start "$GRAPHITI_CONTAINER" ;;
  restart-graphiti-mcp) docker restart "$GRAPHITI_CONTAINER" ;;
  *) echo "usage: $0 {inventory|fix-backup-dir|build-graphiti-mcp|provision-graphiti-mcp|verify-graphiti-mcp|diagnose-graphiti-mcp|inspect-egress-policy|allow-runtime-egress|g34d-live|stop-graphiti-mcp|start-graphiti-mcp|restart-graphiti-mcp}" >&2; exit 2 ;;
esac
