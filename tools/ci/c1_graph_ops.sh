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
# .github/workflows/c1-graph-ops.yml on the repository's C1 runner
# (self-hosted, l9-memory). It configures and tests the host; it never copies
# repository code onto the host and never patches a running release.
#
# Operations (first argument):
#   inventory           read-only facts: identity, containers, network, Neo4j/GDS,
#                       /srv/l9 permissions, the running release. Prints no secret.
#   fix-backup-dir      make /srv/l9/backups group-writable for l9deploy, so
#                       l9-deploy's backup step (run as `actions`) can create
#                       /srv/l9/backups/<project>/<environment>.
#
# Secrets are never printed. Environment variable NAMES may be printed; values never.
set -euo pipefail

NEO4J_CONTAINER="${NEO4J_CONTAINER:-l9-memory-graph-neo4j}"
APP_CONTAINER="${APP_CONTAINER:-l9-graphiti-memory-app-1}"
GRAPHITI_CONTAINER="${GRAPHITI_CONTAINER:-l9-graphiti-mcp}"
NETWORK="${NETWORK:-l9-runtime}"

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
  echo "before:"; ls -ld /srv/l9 /srv/l9/backups 2>&1 || true
  docker run --rm --user 0 --network none --entrypoint sh -v /srv/l9:/srv/l9 "$image" -c \
    "install -d -o 0 -g $gid -m 2770 /srv/l9/backups && chmod g+x /srv/l9"
  echo "after:"; ls -ld /srv/l9 /srv/l9/backups
}

case "${1:-}" in
  inventory) op_inventory ;;
  fix-backup-dir) op_fix_backup_dir ;;
  *) echo "usage: $0 {inventory|fix-backup-dir}" >&2; exit 2 ;;
esac
