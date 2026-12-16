#!/usr/bin/env bash
# Refuse unless a release tag is an annotated v<MAJOR.MINOR.PATCH> tag whose
# commit is on the default branch (ADR-022, 2026-12-15 amendment; C6 audit).
#
#   GH_REPO=<owner/name> DEFAULT_BRANCH=<branch> TAG=<vX.Y.Z> \
#     [EXPECTED_COMMIT=<40-hex>] bash scripts/require_release_tag_on_main.sh
#
# publish.yml and release-container.yml run this before they build anything.
# Both may be started on a tag ref, and a workflow started on a tag runs the
# workflow file of that tag, so a tag minted on a branch that never reached the
# default branch would otherwise publish that branch's code. The receipt
# admission check reads the default branch, but it binds a version and digests,
# not where the tag points; this binds the tag itself.
#
# Every fact comes from the GitHub REST API (`gh api`), never from the local
# clone: a tag run's checkout holds the tag as a lightweight ref and is often
# shallow, so neither `git cat-file -t` nor `git merge-base` would observe what
# the remote holds. On success the commit is printed on stdout.
set -euo pipefail

: "${GH_REPO:?GH_REPO is required}"
: "${DEFAULT_BRANCH:?DEFAULT_BRANCH is required}"
: "${TAG:?TAG is required}"

refuse() {
  echo "refusing release tag ${TAG}: $*" >&2
  exit 1
}

[[ "${TAG}" =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || refuse "not a v<MAJOR.MINOR.PATCH> tag"

ref_json="$(gh api "repos/${GH_REPO}/git/ref/tags/${TAG}")" || refuse "refs/tags/${TAG} does not exist"
ref_name="$(jq -r '.ref' <<<"${ref_json}")"
ref_type="$(jq -r '.object.type' <<<"${ref_json}")"
ref_sha="$(jq -r '.object.sha' <<<"${ref_json}")"
[[ "${ref_name}" == "refs/tags/${TAG}" ]] || refuse "the API answered ${ref_name}, not refs/tags/${TAG}"
[[ "${ref_type}" == tag ]] || refuse "a lightweight tag (object type ${ref_type}); release tags are annotated"

tag_json="$(gh api "repos/${GH_REPO}/git/tags/${ref_sha}")" || refuse "tag object ${ref_sha} is unreadable"
target_type="$(jq -r '.object.type' <<<"${tag_json}")"
commit="$(jq -r '.object.sha' <<<"${tag_json}")"
[[ "${target_type}" == commit ]] || refuse "the tag object points at a ${target_type}, not a commit"
[[ "${commit}" =~ ^[0-9a-f]{40}$ ]] || refuse "the tag's commit ${commit} is not a 40-hex revision"

# Trusted source identity (WP7): with the release-tag App's slug configured
# (vars.RELEASE_TAG_APP_SLUG), the tag must have been written by that App, whose
# git identity is "<slug>[bot]". Without it the author is reported, unverified,
# and release governance (scripts/check_release_governance.py --live) keeps
# the manual approval in place.
tagger="$(jq -r '.tagger.name // ""' <<<"${tag_json}")"
if [[ -n "${RELEASE_TAG_APP_SLUG:-}" ]]; then
  [[ "${tagger}" == "${RELEASE_TAG_APP_SLUG}[bot]" ]] \
    || refuse "it was written by ${tagger:-nobody}, not the release-tag App ${RELEASE_TAG_APP_SLUG}[bot]"
else
  echo "warning: release tag author ${tagger:-unknown} is unverified (RELEASE_TAG_APP_SLUG unset)" >&2
fi

if [[ -n "${EXPECTED_COMMIT:-}" && "${commit}" != "${EXPECTED_COMMIT}" ]]; then
  refuse "it points at ${commit}, but this run is at ${EXPECTED_COMMIT}"
fi

# compare/<commit>...<default branch>: "ahead" or "identical" means the commit
# is an ancestor of (or equal to) the default branch's tip. "behind" and
# "diverged" mean it is not, and anything else is not an answer.
status="$(gh api "repos/${GH_REPO}/compare/${commit}...${DEFAULT_BRANCH}" --jq '.status')" \
  || refuse "could not compare ${commit} with ${DEFAULT_BRANCH}"
case "${status}" in
  ahead | identical) ;;
  *) refuse "${commit} is not on ${DEFAULT_BRANCH} (compare: ${status})" ;;
esac

echo "${commit}"
