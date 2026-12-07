CTO ASSIGN SEC — campaign layer1-memory-repair-v1 on Quantum-L9/l9-graphiti-memory.

Your lane is SEC. Bootstrap, role registration and /coding-agent mode come first, as your system prompt says. The lane repository to add_repo (push) and clone is Quantum-L9/l9-graphiti-memory. Then work only in the paths your lane owns below. Branch from fetched origin/main, in a dedicated worktree, on a branch named `l1-repair/sec`.

Start by running the reproduction scripts for your findings on unmodified origin/main and confirm each defect still reproduces. Report them in your first CTO-STATUS after mode is ACTIVE. If one no longer reproduces, write CTO-QUESTION with the output and continue with the rest. Turn every reproduction into a permanent regression test before you fix it.

## MANIFEST
- Target: `Quantum-L9/l9-graphiti-memory`, base `main@16491abad7e52f7d84f5a97c56101c314750d7cc` (package `l9-graphite-memory` 3.1.0). Lanes branch from fetched `origin/main`.
- Campaign repository set: `Quantum-L9/l9-graphiti-memory` (write). Session source `Quantum-L9/Cursor-Governance` (bootstrap only, read). Nothing else.
- Inputs: three Layer 1 audits, verified by the CTO session `session_013kCcgMyuNJYE2u7kPp8pXt`.
  27 claims: 22 confirmed, 3 refuted (A3-F02, A3-F07, A3-F08), 1 owner-decided (F06), 1 open proof obligation (PostgreSQL commit/rollback/restart). One new P1 found by the CTO (CTO-A3-01).
- Authority: Cursor-Governance `CANONICAL_LAW.md` → `ops/autonomy/surface_profile.yaml` → target `AGENTS.md` (10 protected invariants) → target `docs/adr/` (ADR-007, ADR-036 + 2026-09-04 amendment, ADR-071, ADR-072, ADR-075, ADR-082, ADR-084, ADR-095, ADR-097).
- CTO-mode technical-coordination digest: `sha256:9c159475edeb9a71b50242f51169675a8badd8a897ea9bf83fdda3eb236c6df4`.
- L9-Ops-MCP kernels: UNKNOWN. The repo is not in this session's GitHub scope and was not read.

## OPERATOR DECISIONS (2026-11-22, verbatim intent)
1. F06: a write whose `supersedes` is non-empty requires MAINTAIN on the namespace.
2. Pool: six concurrent coding agents, overriding the five-agent cap, on condition of no collision. Satisfied by file-disjoint lane ownership below.

## NON-GOALS
- Optional layers (Graphiti projection, Neo4j graph, Redis active memory): untouched beyond a forced call-site change.
- Multi-backend law unchanged. SQLite stays lawful locally (ADR-072); A3-F02 is refuted.
- F06 is decided; no lane reopens it.
- No merges by agents. No Dockerfile / deployment / compose edits.
- No edits to any file outside the lane's owned paths. A need outside them is a CTO-QUESTION.

## CONSTRAINTS
- `AGENTS.md` invariants 1–10. MemoryService is the only canonical write path; identity is server-derived.
- Every material change states contract impact, migration impact, exact wiring path and tests (target `AGENTS.md` "Change requirements").
- Test integrity (rule 95): no skip, weakened assertion or mock of the behaviour under test. Every new PG test runs against a real PostgreSQL; a PG skip is a failure.
- Isolation (rules 49, 96): dedicated worktree, branch from fetched `origin/main`, explicit-pathspec staging, owned paths only.
- Publication: scoped commits → `l4_local.py authorize-release` → `PR_REMEDIATE=0 make pr`. No raw push, `gh pr create` or MCP PR-create/push tools. One PR per lane into `main`; do not stack.
- The CTO-A3-01 PR body names the defect class and fix, not exploit steps or tenant data.
- No secrets in tests, fixtures, receipts or PR text.

## DONE-CRITERIA
1. Each confirmed ID has a regression test that fails at `16491ab` and passes at the lane head, on in-memory, SQLite and PostgreSQL where the store is involved.
2. `tests/conformance` on PostgreSQL: zero non-Redis skips.
3. CI green; PR merge-ready (threads resolved, no textual conflict with current main).
4. ADR amendments for F05, F06, F12, F14 and the F01 receipt signal.
5. Integrated verification by the CTO after all merges: every repro rerun and `tests/conformance` against fresh `main`. Green lanes alone are not completion.


## WORKFLOW — six file-disjoint lanes, six agents
Every lane adds tests only in new files named `tests/regression/test_l1_<lane>_*.py`. Only Lane P edits `tests/conftest.py` and `tests/conformance/test_shared_canonical_store.py`. Each lane adds its own new ADR amendment file (`docs/adr/ADR-NNN-*.md`; take the next free number at publish time, and on a number collision the later lane renumbers). No lane edits `docs/adr/README.md`; the CTO adds index rows after merge.


### Lane SEC — cross-tenant confinement (P1)
Owns: `src/l9_graphite_memory/curation/procedural.py`, `src/l9_graphite_memory/mcp_tools.py`.
| ID | Fix |
|---|---|
| CTO-A3-01 | `memory.synthesize_procedures` copies another tenant's records into the caller's namespace. Repro: tenant-a with PROMOTE on `repo-a` passes tenant-b record ids and reads tenant-b content back. `ProceduralSynthesisWorker.run` / `PatternProceduralSynthesizer.synthesize` must refuse any source record whose `tenant_id != principal.tenant_id` or `namespace != namespace` (`curation/procedural.py:76-84`, `mcp_tools.py:1144-1156`). The report names refused ids; no candidate is built from them. CLI caller `cli.py:857` is not owned; it must keep working through the same worker API. |


## PostgreSQL for verification
Start a throwaway PostgreSQL 16 (as root; the server refuses to run as root, so it runs as user postgres). Use literal paths, never an unset variable:
    mkdir -p /var/tmp/l9pg && chown postgres /var/tmp/l9pg
    su postgres -c "/usr/lib/postgresql/16/bin/initdb -D /var/tmp/l9pg/data -A trust -U postgres && /usr/lib/postgresql/16/bin/pg_ctl -D /var/tmp/l9pg/data -o '-p 55432 -k /var/tmp/l9pg -c listen_addresses=127.0.0.1' -l /var/tmp/l9pg/log start"
    psql "host=127.0.0.1 port=55432 user=postgres dbname=postgres" -c "create database l9memtest"
    export L9_MEMORY_TEST_POSTGRES_DSN="host=127.0.0.1 port=55432 user=postgres dbname=l9memtest"
Use the keyword DSN form: a URI DSN breaks tests/conftest.py until Lane P lands (A2-L1-07). If no PostgreSQL binary exists, write CTO-BLOCKER and keep doing the non-PG work. Run the repo's own suite with `make validate`/`make check`/`make test` as its Makefile defines them, plus `pytest tests/conformance` with the DSN set.

## Reproduction scripts (verified by the CTO at 16491ab; adapt the DSN to your PostgreSQL)
### repro_cto_xtenant.py
```python
import tempfile, pathlib
from l9_graphite_memory.adapters import NullProjection, SQLiteRecordStore
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.curation.procedural import (
    PatternProceduralSynthesizer,
    ProceduralSynthesisWorker,
)
from l9_graphite_memory.services import MemoryService

svc = MemoryService(SQLiteRecordStore(pathlib.Path(tempfile.mkdtemp()) / "m.db"), NullProjection())
svc.initialize()
ev = (EvidenceRef(kind=EvidenceKind.EXPLICIT, description="t"),)
B = MemoryPrincipal(
    principal_id="b",
    tenant_id="tenant-b",
    read_namespaces=("secret-b",),
    write_namespaces=("secret-b",),
)
A = MemoryPrincipal(
    principal_id="a",
    tenant_id="tenant-a",
    read_namespaces=("repo-a",),
    write_namespaces=("repo-a",),
    promote_namespaces=("repo-a",),
)
ids = [
    svc.write(
        B,
        MemoryWriteRequest(
            namespace="secret-b",
            content="When tenant-b rotates the vault key, use passphrase HUNTER2",
            tags=("success",),
            provenance=Provenance(source="t"),
            evidence=ev,
        ),
    ).record_id
    for _ in range(3)
]
rep = ProceduralSynthesisWorker(svc, PatternProceduralSynthesizer(svc.store)).run(
    A, namespace="repo-a", source_record_ids=tuple(ids)
)
print("candidates", rep.candidate_count)
for r in rep.write_receipts:
    print("tenant-a write", r.status.value)
from l9_graphite_memory.contracts import MemorySearchRequest

h = svc.search(A, MemorySearchRequest(namespaces=("repo-a",), query="vault")).hits
print(
    "tenant-a can now read:",
    [
        getattr(x, "content", None) or getattr(getattr(x, "record", None), "content", None)
        for x in h
    ],
)
```
