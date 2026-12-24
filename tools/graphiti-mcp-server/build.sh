#!/usr/bin/env bash
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tools/graphiti-mcp-server/build.sh
#   layer: ci
#   owner: memory-control-plane
#   status: active
#   version: 3.4.13
#   updated: 2026-12-24
#
# Build the C1 Graphiti MCP server image: the official getzep/graphiti
# mcp_server at tag v0.30.2 (commit pinned below), graphiti-core 0.30.2, plus
# the reviewed l9-graphiti-mcp-v0.30.2.patch (README.md says why).
#
# Two stages. .github/workflows/graphiti-mcp-image.yml runs both and publishes the
# result (ADR-022, amendment 2026-12-24); this script publishes nothing:
#
#   build.sh source <out.tar>   fetch the pinned upstream commit, verify it and
#                               the patch hash, apply the patch, put config.yaml
#                               in place, and write the mcp_server build context
#                               as a tarball.
#   build.sh image <context.tar> <tag>
#                               docker build that context with graphiti-core
#                               0.30.2 and check the image's versions and
#                               configuration.
set -euo pipefail

UPSTREAM_REPO="https://github.com/getzep/graphiti.git"
UPSTREAM_TAG="v0.30.2"
UPSTREAM_COMMIT="eaa4128681bc53487138a4bbc22d58336ebe70d2"
GRAPHITI_CORE_VERSION="0.30.2"
MCP_VERSION="1.27.2"
MCP_SERVER_VERSION="1.1.0"
PATCH_SHA256="185f414fc35f202dca2c2a9a642bfbadda0c95ca911df7087a7779b4a681c73d"

here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT

stage_source() {
  local out="${1:?usage: build.sh source <out.tar>}"
  local patch="$here/l9-graphiti-mcp-v0.30.2.patch"
  echo "$PATCH_SHA256  $patch" | sha256sum -c -
  git init -q "$work/src"
  git -C "$work/src" fetch -q --depth 1 "$UPSTREAM_REPO" "refs/tags/$UPSTREAM_TAG"
  git -C "$work/src" -c advice.detachedHead=false checkout -q FETCH_HEAD
  local actual
  actual="$(git -C "$work/src" rev-parse HEAD)"
  if [[ "$actual" != "$UPSTREAM_COMMIT" ]]; then
    echo "upstream $UPSTREAM_TAG is $actual, expected $UPSTREAM_COMMIT; refusing" >&2
    exit 1
  fi
  git -C "$work/src" apply --check "$patch"
  git -C "$work/src" apply "$patch"
  # Upstream's own configuration names other models; the image carries ours.
  cp "$here/config.yaml" "$work/src/mcp_server/config/config.yaml"
  tar -C "$work/src/mcp_server" --sort=name --owner=0 --group=0 --numeric-owner \
    --mtime='@0' -cf "$out" .
  echo "source: $UPSTREAM_TAG@$UPSTREAM_COMMIT + patch $PATCH_SHA256 -> $out ($(sha256sum "$out" | cut -d' ' -f1))"
}

stage_image() {
  local context="${1:?usage: build.sh image <context.tar> <tag>}"
  local tag="${2:?usage: build.sh image <context.tar> <tag>}"
  mkdir -p "$work/ctx"
  tar -C "$work/ctx" -xf "$context"
  # --network host: a build container on Docker's default bridge may be unable to
  # resolve external names (seen on the old C1, run 47153255994). Only the build
  # steps use the host network.
  docker build --network host -f "$work/ctx/docker/Dockerfile.standalone" \
    --build-arg "GRAPHITI_CORE_VERSION=$GRAPHITI_CORE_VERSION" \
    --build-arg "MCP_SERVER_VERSION=$MCP_SERVER_VERSION" \
    --build-arg "VCS_REF=$UPSTREAM_COMMIT" \
    --label "io.l9.graphiti-mcp.patch-sha256=$PATCH_SHA256" \
    --label "io.l9.graphiti-mcp.upstream=$UPSTREAM_TAG@$UPSTREAM_COMMIT" \
    -t "$tag" "$work/ctx"
  local core
  core="$(docker run --rm --network none --entrypoint cat "$tag" /app/mcp/.graphiti-core-version)"
  [[ "$core" == "$GRAPHITI_CORE_VERSION" ]] || { echo "graphiti-core-version is $core" >&2; exit 1; }
  docker run --rm --network none --entrypoint /app/mcp/.venv/bin/python "$tag" -c \
    'import importlib.metadata as m; [print(p, m.version(p)) for p in ("graphiti-core", "mcp", "openai", "neo4j")]' \
    | tee "$work/versions.txt"
  grep -qx "graphiti-core $GRAPHITI_CORE_VERSION" "$work/versions.txt"
  grep -qx "mcp $MCP_VERSION" "$work/versions.txt"
  docker run --rm --network none --entrypoint cat "$tag" /app/mcp/config/config.yaml \
    | cmp - "$here/config.yaml" || { echo "the image does not carry config.yaml" >&2; exit 1; }
  echo "built $tag: $(docker image inspect --format '{{.Id}}' "$tag"), graphiti-core $core, patch $PATCH_SHA256"
}

case "${1:-}" in
  source) shift; stage_source "$@" ;;
  image) shift; stage_image "$@" ;;
  *) echo "usage: build.sh {source <out.tar>|image <context.tar> <tag>}" >&2; exit 2 ;;
esac
