# syntax=docker/dockerfile:1.7
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: Dockerfile
#   layer: deployment
#   owner: memory-control-plane
#   status: active
#   version: 3.4.13
#   updated: 2026-12-24
#
# The one OCI carrier for the hosted Memory 3.0 service (ADR-098): the existing
# l9-memory-server, Streamable HTTP on /mcp, over the canonical PostgreSQL
# store. It adds no server, route or credential of its own. ADR-100 makes the
# hosted door Auth0 OAuth only; signed-agent HMAC and static bearer are not
# hosted doors. The door is the package's OAuth resource server (ADR-102,
# http_auth_mode=oauth) with operator-bound actors (ADR-103); the carrier
# starts on that mode and refuses every other (issue #108).
#
# Publication is not done here. The l9-ci-core container-release action builds
# this file once, pushes one immutable digest and requests the deployment
# (.github/workflows/release-container.yml); l9-deploy runs it from
# .l9/deployment.yaml. A local `docker build` is a test build only.

# Base images are pinned by index digest; build with --platform linux/amd64.
# ghcr.io/astral-sh/uv:0.8.4-python3.13-bookworm-slim
FROM ghcr.io/astral-sh/uv@sha256:b93f8bbb995fa6469a40978d63278714c442eac4208f7e29529fcd2215584521 AS builder

# Source identity is required, not defaulted: the release action passes the
# exact commit as L9_SOURCE_REVISION, and an image that cannot name its source
# is never built.
ARG L9_SOURCE_REVISION
RUN case "${L9_SOURCE_REVISION:-}" in \
      *[!0-9a-f]*|"") echo "L9_SOURCE_REVISION must be the 40-hex source commit" >&2; exit 1 ;; \
    esac \
    && test "${#L9_SOURCE_REVISION}" -eq 40 \
    || { echo "L9_SOURCE_REVISION must be the 40-hex source commit" >&2; exit 1; }

WORKDIR /build
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

COPY pyproject.toml uv.lock README.md LICENSE MANIFEST.in ./
COPY src ./src
# Dependencies: the locked server and postgres extras, from wheels only, so no
# third-party setup script runs. The package itself is then built from this
# source and installed as a wheel, not an editable checkout, so the runtime
# holds no source tree.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-build --no-install-project --extra server --extra postgres --extra graph-intelligence
RUN --mount=type=cache,target=/root/.cache/uv \
    uv build --wheel --out-dir /build/dist \
    && uv pip install --python /opt/venv/bin/python --no-deps --no-build /build/dist/*.whl

# python:3.13-slim-bookworm
FROM python@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3 AS runtime

ARG L9_SOURCE_REVISION
LABEL org.opencontainers.image.title="l9-graphite-memory" \
      org.opencontainers.image.version="3.4.13" \
      org.opencontainers.image.revision="${L9_SOURCE_REVISION}" \
      org.opencontainers.image.source="https://github.com/Quantum-L9/l9-graphiti-memory"

# Settings loading creates data_dir and state_dir if missing. They exist here,
# root-owned and read-only to the service, so startup needs no writable path and
# no SQLite ledger can be created even if the root filesystem were writable.
RUN groupadd --gid 10001 memory \
    && useradd --uid 10001 --gid memory --no-create-home --home-dir /nonexistent \
       --shell /usr/sbin/nologin memory \
    && install -d -o root -g root -m 0555 \
       /var/lib/l9-memory /var/lib/l9-memory/data /var/lib/l9-memory/state

COPY --from=builder /opt/venv /opt/venv
# The graph-enabled profile's single active projection manifest travels with
# the image, read-only, so the admitted target identity is the one the artifact
# was built from. The graph-off profile never reads it.
# Plain COPY, then chmod the file only: BuildKit applies a COPY --chmod mode to the
# parent directories it creates as well, so --chmod=0444 left /etc/l9-memory
# dr--r--r-- and the non-root runtime user could not reach the manifest (the
# v3.4.2 release-container carrier smoke, run 47191010233).
COPY config/projections/facts-v9.yaml /etc/l9-memory/projections/facts-v9.yaml
RUN chmod 0444 /etc/l9-memory/projections/facts-v9.yaml

# The hosted profile has exactly one canonical store. The guard refuses to start
# on anything but authenticated HTTP over PostgreSQL, so a missing or overridden
# setting stops the container instead of serving from a local SQLite ledger.
# The door is checked last: ADR-100 admits only Auth0 OAuth, so the one admitted
# L9_MEMORY_HTTP_AUTH_MODE is oauth (ADR-102). Unset, signed-agent, bearer and
# any other value refuse, and so does oauth without its issuer. The server
# itself still refuses an issuer that is not https, a missing or administrator
# grant map, and a malformed actor map. Overriding the entrypoint bypasses this
# guard, so l9-deploy runs the image entrypoint (issue #108).
COPY --chmod=0755 <<'EOF' /usr/local/bin/l9-memory-carrier
#!/bin/sh
set -eu
refuse() {
  echo "l9-memory-carrier: $1; the hosted Memory service has no fallback" >&2
  exit 64
}
[ "${L9_MEMORY_STORE_BACKEND:-}" = "postgres" ] \
  || refuse "L9_MEMORY_STORE_BACKEND must be postgres"
[ -n "${L9_MEMORY_POSTGRES_DSN:-}" ] \
  || refuse "L9_MEMORY_POSTGRES_DSN is required"
[ "${L9_MEMORY_HTTP_AUTH_REQUIRED:-}" = "true" ] \
  || refuse "L9_MEMORY_HTTP_AUTH_REQUIRED must be true"
# No other projection backend: the scalar backend is off in both admitted
# configurations (manifest mode compiles targets from the manifest).
[ "${L9_MEMORY_PROJECTION_BACKEND:-none}" = "none" ] \
  || refuse "L9_MEMORY_PROJECTION_BACKEND must be none"
[ "${L9_MEMORY_ACTIVE_BACKEND:-none}" = "none" ] \
  || refuse "L9_MEMORY_ACTIVE_BACKEND must be none"
# Exactly two admitted projection configurations: graph-off (the rollback
# carrier) and the graph-enabled manifest carrier. A missing or partial graph
# binding stops the container instead of serving graph-off as success.
case "${L9_MEMORY_PROJECTION_RUNTIME:-legacy}" in
  legacy)
    [ "${L9_MEMORY_GRAPH_BACKEND:-none}" = "none" ] \
      || refuse "L9_MEMORY_GRAPH_BACKEND must be none when L9_MEMORY_PROJECTION_RUNTIME=legacy" ;;
  manifest)
    [ "${L9_MEMORY_GRAPH_BACKEND:-none}" = "neo4j" ] \
      || refuse "L9_MEMORY_GRAPH_BACKEND must be neo4j when L9_MEMORY_PROJECTION_RUNTIME=manifest"
    [ -n "${L9_MEMORY_PROJECTION_MANIFEST:-}" ] \
      || refuse "L9_MEMORY_PROJECTION_MANIFEST is required when L9_MEMORY_PROJECTION_RUNTIME=manifest"
    [ -r "${L9_MEMORY_PROJECTION_MANIFEST}" ] \
      || refuse "L9_MEMORY_PROJECTION_MANIFEST must be a readable file"
    [ -n "${L9_MEMORY_GRAPH_NEO4J_URI:-}" ] \
      || refuse "L9_MEMORY_GRAPH_NEO4J_URI is required when L9_MEMORY_GRAPH_BACKEND=neo4j"
    # The established configuration name (config/loader.py maps
    # GRAPHITI_MCP_URL to settings.graphiti_mcp_url); a prefixed variant here
    # would refuse the exact environment the loader accepts.
    [ -n "${GRAPHITI_MCP_URL:-}" ] \
      || refuse "GRAPHITI_MCP_URL is required when L9_MEMORY_PROJECTION_RUNTIME=manifest" ;;
  *)
    refuse "L9_MEMORY_PROJECTION_RUNTIME must be legacy or manifest" ;;
esac
case "${L9_MEMORY_HTTP_AUTH_MODE:-}" in
  oauth)
    [ -n "${L9_MEMORY_HTTP_OAUTH_ISSUER:-}" ] \
      || refuse "L9_MEMORY_HTTP_OAUTH_ISSUER is required by the hosted OAuth door (ADR-102)" ;;
  signed-agent|bearer)
    refuse "L9_MEMORY_HTTP_AUTH_MODE=${L9_MEMORY_HTTP_AUTH_MODE} is not a hosted door (ADR-100)" ;;
  *)
    refuse "L9_MEMORY_HTTP_AUTH_MODE must be oauth, the hosted door (ADR-100, ADR-102)" ;;
esac
# Graph-on: the projection worker runs beside the server inside this one
# release container, because l9-deploy renders a single service and the worker
# must hold the exact same store, manifest and graph binding as the server;
# sharing the container environment is that guarantee. It is a continuous loop
# on the existing outbox lease protocol, not a one-shot invocation. The
# supervisor stops the container when either process exits, so the compose
# restart policy restarts both together: a worker that died silently under a
# healthy server would strand delivery and erasure obligations.
# Graph-off keeps the plain server exec: there is nothing to deliver.
if [ "${L9_MEMORY_GRAPH_BACKEND:-none}" = "neo4j" ]; then
  l9-memory-worker --interval "${L9_MEMORY_WORKER_INTERVAL_SECONDS:-5}" &
  worker=$!
  l9-memory-server --transport http --host 0.0.0.0 --port 8200 "$@" &
  server=$!
  stop() { kill -TERM "$server" "$worker" 2>/dev/null || true; }
  trap 'stop' TERM INT
  while kill -0 "$server" 2>/dev/null && kill -0 "$worker" 2>/dev/null; do
    sleep 1 &
    wait $! || true
  done
  if ! kill -0 "$server" 2>/dev/null; then
    echo "l9-memory-carrier: server exited; stopping the projection worker" >&2
  else
    echo "l9-memory-carrier: projection worker exited; stopping the server" >&2
  fi
  stop
  wait || true
  exit 1
fi
exec l9-memory-server --transport http --host 0.0.0.0 --port 8200 "$@"
EOF

ENV PATH="/opt/venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HOME=/nonexistent \
    L9_MEMORY_DATA_DIR=/var/lib/l9-memory/data \
    L9_MEMORY_STATE_DIR=/var/lib/l9-memory/state \
    L9_SOURCE_REVISION="${L9_SOURCE_REVISION}" \
    L9_MEMORY_STORE_BACKEND=postgres \
    L9_MEMORY_HTTP_AUTH_REQUIRED=true \
    L9_MEMORY_PROJECTION_BACKEND=none \
    L9_MEMORY_PROJECTION_RUNTIME=legacy \
    L9_MEMORY_GRAPH_BACKEND=none \
    L9_MEMORY_ACTIVE_BACKEND=none \
    L9_MEMORY_JSON_LOGS=1

USER 10001:10001
WORKDIR /
EXPOSE 8200

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8200/readyz', timeout=3)"]

ENTRYPOINT ["/usr/local/bin/l9-memory-carrier"]
