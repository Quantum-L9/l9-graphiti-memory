# l9-graphiti-memory repository-owned Make implementation.
#
# REPOSITORY-OWNED: hand-maintained, never generated, never rewritten by Core's
# repository-execution reconcile. The root Makefile is Core's generated make-v2
# facade (Quantum-L9/l9-ci-core tools/l9_repo/facades/make-v2.mk); it routes
# setup / validate / check / test-fast / test to the repo-* leaves below and
# runs every recipe under `bash -eu -o pipefail -c`.
#
# Each phase does one thing, once (issue #404, ADR-104 amendment 2026-12-22):
#
#   setup     -> the locked environment
#   validate  -> structure: the lock, the packs and manifests, the wiring, the
#                imports. No test, benchmark or build
#   check     -> ruff check, ruff format --check, mypy and the code validators
#   test-fast -> a bounded selection for a local run; no CI event runs it
#   test      -> the full pytest suite, active-memory tests included
#
# Release validation is not a phase. `make repo-release-validation` runs
# scripts/validate_release.sh; ci.yml's nightly lane runs it on main and
# publish.yml runs the script for the exact released revision.
#
# Core runs each phase as its own `make` process, so nothing here relies on
# state a previous phase exported: every phase puts the locked environment on
# PATH itself. Without PostgreSQL, Redis, Neo4j or model keys the suite's
# environment-gated cases skip; ci.yml's nightly lane runs them.
#
# This file implements no organization governance and no publication.

# CI installs uv with astral-sh/setup-uv and pins no uv version (the action's
# default resolves the latest release), so uv is installed only when absent,
# unpinned the same way, into an untracked bootstrap environment under build/.
# Set UV_VERSION to pin one.
UV_VERSION ?=
UV_BOOTSTRAP := $(CURDIR)/build/uv-bootstrap
UV_REQUIREMENT := uv$(if $(UV_VERSION),==$(UV_VERSION))

# The locked environment `uv sync` creates, put first on PATH for every recipe
# the way CI's "Put uv venv on PATH" step does.
#
# setup-uv also leaves uv itself on PATH for every later step of CI's validate
# job, and what runs there depends on it: the installed-wheel proofs
# (tests/integration/remote_mcp_harness.py, scripts/validate_release.sh)
# install the built wheel with `uv pip install --target`, and the venv
# `uv sync` creates carries no pip to fall back on. Core runs each phase as its
# own make process, so a uv that repo-setup had to bootstrap must be on PATH
# here, for every phase, or validate runs in a different environment from the
# one CI's job gives the same tests. It is appended, never prepended: a uv
# already on PATH still wins, and the bootstrap's own python and pip never
# shadow the locked environment's.
VENV := $(CURDIR)/.venv
export PATH := $(VENV)/bin:$(PATH):$(UV_BOOTSTRAP)/bin
export PYTHONPATH := $(CURDIR)/src

# The extras every job that runs the suite needs; publish.yml must sync them too
# (tests/regression/test_validation_evidence_v001.py).
UV_SYNC_EXTRAS := --extra dev --extra server --extra postgres --extra active --extra zep

# V-001 (ADR-101, tools/assurance/generate_validation_evidence.py) admits only
# the skip reasons declared in tools/assurance/suite_skip_allowlist.json for the
# selected profile. `local` (SKIP-101..104) is for a machine without PostgreSQL,
# Redis and the pinned semantic authority. A caller that provides them sets
# L9_SUITE_PROFILE=ci for the strict verdict, as ci.yml's nightly lane does.
L9_SUITE_PROFILE ?= local
export L9_SUITE_PROFILE

.PHONY: \
	repo-setup \
	repo-validate \
	repo-suite-base \
	repo-release-validation \
	repo-check \
	repo-test-fast \
	repo-test

# ---------------------------------------------------------------------------
# Portable make-v2 ABI.
# ---------------------------------------------------------------------------
repo-setup: ## Sync the locked environment CI uses
	@uv_bin="$$(command -v uv || true)"; \
	if [ -z "$$uv_bin" ]; then \
		echo "uv not found; installing $(UV_REQUIREMENT) into $(UV_BOOTSTRAP)"; \
		python3 -m venv "$(UV_BOOTSTRAP)"; \
		"$(UV_BOOTSTRAP)/bin/python" -m pip install --quiet "$(UV_REQUIREMENT)"; \
		uv_bin="$(UV_BOOTSTRAP)/bin/uv"; \
	fi; \
	"$$uv_bin" --version; \
	"$$uv_bin" sync --frozen --no-install-project --no-build $(UV_SYNC_EXTRAS)

# Structure only. Each static validator is in exactly one of repo-validate and
# repo-check; scripts/validate_release.sh runs them all again for a release. The
# product-topology and ProductManifest checks are in neither: they need the
# pinned semantic authority checkout, which that script requires to publish.
repo-validate: ## Lock, packs, manifests, wiring and imports; runs no test
	uv lock --check
	python3 tools/assurance/validate_adrs.py
	python3 tools/assurance/validate_projection_manifests.py config/projections/facts-v8.yaml
	python3 tools/assurance/validate_harvest_coverage.py
	python3 tools/assurance/check_config_drift.py
	python3 tools/assurance/audit_package_wiring.py
	python3 -c "import l9_graphite_memory.cli, l9_graphite_memory.runtime, l9_graphite_memory.server"

repo-check: ## ruff check, ruff format --check, mypy and the code validators
	ruff check .
	ruff format --check .
	mypy src/l9_graphite_memory
	python tools/assurance/check_active_memory_public_api.py
	python3 tools/assurance/check_layer_boundaries.py
	python3 tools/assurance/check_recursive_alignment.py
	python3 tools/assurance/check_memory_write_bypass.py
	python3 tools/assurance/check_source_quality.py
	python3 tools/assurance/check_secrets.py

# make-v2's bounded selection: the layers that need no PostgreSQL, Redis, Neo4j,
# model key or built wheel. Core's check runs no test phase on a pull request
# (TEST-NIGHTLY, founder decision 2026-12-21); ci.yml's PR lane does.
repo-test-fast: ## Run the bounded pull-request test selection
	pytest -q -p no:cacheprovider tests/unit tests/regression tests/security

# The full suite, without writing a pytest cache into the tree.
repo-test: ## Run the full pytest suite
	pytest -q -p no:cacheprovider

# scripts/validate_release.sh with its suite base made resolvable first. ci.yml's
# nightly `release-validation` job runs this target, with PostgreSQL, Redis,
# L9_SUITE_PROFILE=ci and the last green nightly's commit as L9_SUITE_BASE_REF.
repo-release-validation: repo-suite-base ## Run scripts/validate_release.sh against a resolved suite base
	ref="$${L9_SUITE_BASE_REF:-}"; \
	if [ -z "$$ref" ] && git rev-parse --is-inside-work-tree >/dev/null 2>&1; then \
		ref="$$(git rev-parse --verify --quiet $(SUITE_BASE_EVENT_REF) || true)"; \
	fi; \
	L9_SUITE_BASE_REF="$$ref" bash scripts/validate_release.sh

# V-001 (ADR-101) compares the suite collected here with the suite collected at
# the merge-base of HEAD and L9_SUITE_BASE_REF (default origin/main), and an
# unresolvable base is UNRESOLVED, which fails the evidence check closed. A
# shallow checkout with no origin/main ref lacks that base, so this makes it
# resolvable first:
#
#   - a caller-set L9_SUITE_BASE_REF is honoured as given: it must already
#     resolve with a merge-base, or this fails (nothing here knows what to
#     fetch for an arbitrary ref);
#   - when the base already resolves and has a merge-base, nothing is fetched
#     (a full clone stays offline);
#   - otherwise refs/heads/main is fetched from origin into
#     refs/remotes/origin/main, unshallowing a shallow checkout so the
#     merge-base exists, and the result is re-checked;
#   - when that fetch fails, the base commit GitHub put in the job's event
#     payload is used instead: pull_request.base.sha, or merge_group.base_sha.
#     Core's checkout strips credentials from origin before consumer code
#     runs, so a private repository's main cannot be fetched there; the event
#     names the base without a network call. That commit must already be in
#     the checkout (Core fetches the candidate at depth 2, which includes the
#     merge commit's base parent) and have a merge-base with HEAD. It is
#     recorded under refs/l9/suite-base, which repo-release-validation hands to
#     scripts/validate_release.sh as L9_SUITE_BASE_REF. It is the pull
#     request's own base, which for a stacked pull request is its parent
#     branch rather than main;
#   - a failed fetch with no usable event base, or a base still without a
#     merge-base, fails with the reason. It never substitutes HEAD or skips
#     the comparison.
#
# Without a git work tree (the release tarball) there is no base to make, and
# scripts/validate_release.sh records that itself.
SUITE_BASE_DEFAULT := origin/main
SUITE_BASE_EVENT_REF := refs/l9/suite-base

repo-suite-base: ## Make the V-001 merge-base (L9_SUITE_BASE_REF, default origin/main) resolvable
	@if ! git rev-parse --is-inside-work-tree >/dev/null 2>&1; then \
		echo "suite base: no git work tree; scripts/validate_release.sh records the base as UNRESOLVED"; \
		exit 0; \
	fi; \
	git update-ref -d $(SUITE_BASE_EVENT_REF) 2>/dev/null || true; \
	ref="$${L9_SUITE_BASE_REF:-$(SUITE_BASE_DEFAULT)}"; \
	resolved() { git rev-parse --verify --quiet "$$ref^{commit}" >/dev/null && git merge-base HEAD "$$ref" >/dev/null 2>&1; }; \
	if resolved; then \
		echo "suite base: $$ref resolves; merge-base $$(git merge-base HEAD "$$ref")"; \
		exit 0; \
	fi; \
	if [ "$$ref" != "$(SUITE_BASE_DEFAULT)" ]; then \
		echo "suite base: L9_SUITE_BASE_REF=$$ref does not resolve to a commit with a merge-base with HEAD; fetch it or unset L9_SUITE_BASE_REF" >&2; \
		exit 1; \
	fi; \
	unshallow=""; \
	if [ "$$(git rev-parse --is-shallow-repository)" = "true" ]; then unshallow="--unshallow"; fi; \
	echo "suite base: fetching refs/heads/main from origin into refs/remotes/origin/main $${unshallow:+(unshallowing)}"; \
	if ! GIT_TERMINAL_PROMPT=0 git fetch --no-tags $$unshallow origin "+refs/heads/main:refs/remotes/origin/main"; then \
		event_base=""; \
		if [ -n "$${GITHUB_EVENT_PATH:-}" ] && [ -r "$${GITHUB_EVENT_PATH}" ]; then \
			event_base="$$(python3 -c 'import json, re, sys; e = json.load(open(sys.argv[1], encoding="utf-8")); b = (e.get("pull_request") or {}).get("base", {}).get("sha") or (e.get("merge_group") or {}).get("base_sha") or ""; print(b if re.fullmatch("[0-9a-f]{40}", b) else "")' "$${GITHUB_EVENT_PATH}")"; \
		fi; \
		if [ -z "$$event_base" ]; then \
			echo "suite base: fetching main from origin failed and the job's event payload names no base commit; V-001 needs the merge-base with origin/main (ADR-101). Fetch it, or set L9_SUITE_BASE_REF to a resolvable base" >&2; \
			exit 1; \
		fi; \
		if ! git rev-parse --verify --quiet "$$event_base^{commit}" >/dev/null || ! git merge-base HEAD "$$event_base" >/dev/null 2>&1; then \
			echo "suite base: fetching main from origin failed, and the event's base commit $$event_base is not in this checkout with a merge-base with HEAD (a depth-1 checkout lacks it). V-001 needs the merge-base (ADR-101): check out at least the merge commit's parents, fetch origin/main, or set L9_SUITE_BASE_REF to a resolvable base" >&2; \
			exit 1; \
		fi; \
		git update-ref $(SUITE_BASE_EVENT_REF) "$$event_base"; \
		echo "suite base: origin/main is unreadable here; using the event's base commit $$event_base; merge-base $$(git merge-base HEAD "$$event_base")"; \
		exit 0; \
	fi; \
	if ! resolved; then \
		echo "suite base: origin/main was fetched but has no merge-base with HEAD" >&2; \
		exit 1; \
	fi; \
	echo "suite base: $$ref resolves; merge-base $$(git merge-base HEAD "$$ref")"
