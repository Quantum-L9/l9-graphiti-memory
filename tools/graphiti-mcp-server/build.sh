#!/usr/bin/env bash
# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tools/graphiti-mcp-server/build.sh
#   layer: ci
#   owner: memory-control-plane
#   status: active
#   version: 3.4.1
#   updated: 2026-12-03
#
# Build the C1 Graphiti MCP server image: the official getzep/graphiti
# mcp_server at tag v0.30.2 (commit pinned below), graphiti-core 0.30.2, plus
# the reviewed l9-graphiti-mcp-v0.30.2.patch (README.md says why). Every input
# is verified before the build; the image's identity is its digest, recorded by
# the caller after push.
#
# Usage: build.sh <image-tag>
set -euo pipefail

UPSTREAM_REPO="https://github.com/getzep/graphiti.git"
UPSTREAM_TAG="v0.30.2"
UPSTREAM_COMMIT="eaa4128681bc53487138a4bbc22d58336ebe70d2"
GRAPHITI_CORE_VERSION="0.30.2"
MCP_SERVER_VERSION="1.1.0"
PATCH_SHA256="c3d7ca461c69c094e9f45e8e197e1a534aaad49383760c32f658d67375a40291"

tag="${1:?usage: build.sh <image-tag>}"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
patch="$here/l9-graphiti-mcp-v0.30.2.patch"
work="$(mktemp -d)"
trap 'rm -rf -- "$work"' EXIT

echo "$PATCH_SHA256  $patch" | sha256sum -c -

git init -q "$work/src"
git -C "$work/src" fetch -q --depth 1 "$UPSTREAM_REPO" "refs/tags/$UPSTREAM_TAG"
git -C "$work/src" -c advice.detachedHead=false checkout -q FETCH_HEAD
actual="$(git -C "$work/src" rev-parse HEAD)"
if [[ "$actual" != "$UPSTREAM_COMMIT" ]]; then
  echo "upstream $UPSTREAM_TAG is $actual, expected $UPSTREAM_COMMIT; refusing" >&2
  exit 1
fi
git -C "$work/src" apply --check "$patch"
git -C "$work/src" apply "$patch"

docker build -f "$work/src/mcp_server/docker/Dockerfile.standalone" \
  --build-arg "GRAPHITI_CORE_VERSION=$GRAPHITI_CORE_VERSION" \
  --build-arg "MCP_SERVER_VERSION=$MCP_SERVER_VERSION" \
  --build-arg "VCS_REF=$UPSTREAM_COMMIT" \
  --build-arg "BUILD_DATE=$(date -u +%Y-%m-%dT%H:%M:%SZ)" \
  --label "io.l9.graphiti-mcp.patch-sha256=$PATCH_SHA256" \
  --label "io.l9.graphiti-mcp.upstream=$UPSTREAM_TAG@$UPSTREAM_COMMIT" \
  -t "$tag" "$work/src/mcp_server"

# Identity checks on the built image (no network, no secret).
core="$(docker run --rm --network none --entrypoint cat "$tag" /app/mcp/.graphiti-core-version)"
[[ "$core" == "$GRAPHITI_CORE_VERSION" ]] || { echo "graphiti-core-version is $core" >&2; exit 1; }
docker run --rm --network none --entrypoint sh "$tag" -c \
  'cd /app/mcp && .venv/bin/python -c "import importlib.metadata as m; [print(p, m.version(p)) for p in (\"graphiti-core\", \"mcp\", \"openai\", \"neo4j\")]"' \
  | tee "$work/versions.txt"
grep -qx "graphiti-core $GRAPHITI_CORE_VERSION" "$work/versions.txt"
grep -qx "mcp 1.27.2" "$work/versions.txt"
echo "built $tag: graphiti-core $core, patch $PATCH_SHA256"
