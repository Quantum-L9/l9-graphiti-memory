CTO ASSIGN STO — campaign layer1-memory-repair-v1 on Quantum-L9/l9-graphiti-memory.

Your lane is STO. Bootstrap, role registration and /coding-agent mode come first, as your system prompt says. The lane repository to add_repo (push) and clone is Quantum-L9/l9-graphiti-memory. Then work only in the paths your lane owns below. Branch from fetched origin/main, in a dedicated worktree, on a branch named `l1-repair/sto`.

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


### Lane STO — RecordStore adapters and runtime
Owns: `src/l9_graphite_memory/ports/record_store.py`, `src/l9_graphite_memory/adapters/{postgres_store,sqlite_store,in_memory_store}.py`, `src/l9_graphite_memory/runtime.py`, `src/l9_graphite_memory/contracts/receipts.py`, `src/l9_graphite_memory/services/outbox_worker.py`, the bypass scanner and its config.
| ID | Fix |
|---|---|
| F01 (P1) | `search_records` caps candidates at `limit*20` by recency before tag/query selection (`postgres_store.py:83-90,889-890`; `sqlite_store.py:797`; in-memory `limit*10`, `in_memory_store.py:288-290`). A tagged record older than 401 newer records disappears with no warning. Push tag selection into SQL, or page until `limit` matches, with one policy in all three stores. Add a truncation signal on `SearchReceipt` (receipts.py), filled in where the service reads it later: the CTO assigns that wiring to SVC after merge. |
| A2-L1-05 (P1) | Add columns before dependent indexes (`postgres_store.py:327-330`). |
| F03 | Read `max(version)` in the init transaction. Refuse when it exceeds `_SCHEMA_VERSION`. Add `ADD COLUMN IF NOT EXISTS` for every column that postdates the first PG schema. |
| A2-L1-06 / F09 / F10 | `runtime.py:314-327`: one store-initialization owner (`build_store` already initializes); a repeat `initialize()` short-circuits when the version is recorded; the cleanup scope covers the whole of `build_runtime` and also closes the graph and active bindings. Do not edit `MemoryService.initialize` (SVC owns that file). |
| F04 | `close()` closes every per-thread connection (registry) or the store uses a bounded pool (`postgres_store.py:166`). |
| F05 | `complete_deletion` takes `ServiceWriteCapability` (ADR-036 2026-09-04 amendment). Update the call site `outbox_worker.py:549` and the scanner guard. Classify the projection/outbox bookkeeping methods as canonical or non-canonical in the lane's ADR amendment. |
| F13 (protocol half) | Add a tenant-scoped read (`get_record(record_id, *, tenant_id)` or `get_scoped_record`) to the protocol and all three stores, keeping the unscoped primitive. Migrate the callers this lane owns (`outbox_worker.py`). Callers in `memory_service.py`, `graph/`, `retrieval/` and `curation/` move in a later CTO ASSIGN. |


## PostgreSQL for verification
Start a throwaway PostgreSQL 16 (as root; the server refuses to run as root, so it runs as user postgres). Use literal paths, never an unset variable:
    mkdir -p /var/tmp/l9pg && chown postgres /var/tmp/l9pg
    su postgres -c "/usr/lib/postgresql/16/bin/initdb -D /var/tmp/l9pg/data -A trust -U postgres && /usr/lib/postgresql/16/bin/pg_ctl -D /var/tmp/l9pg/data -o '-p 55432 -k /var/tmp/l9pg -c listen_addresses=127.0.0.1' -l /var/tmp/l9pg/log start"
    psql "host=127.0.0.1 port=55432 user=postgres dbname=postgres" -c "create database l9memtest"
    export L9_MEMORY_TEST_POSTGRES_DSN="host=127.0.0.1 port=55432 user=postgres dbname=l9memtest"
Use the keyword DSN form: a URI DSN breaks tests/conftest.py until Lane P lands (A2-L1-07). If no PostgreSQL binary exists, write CTO-BLOCKER and keep doing the non-PG work. Run the repo's own suite with `make validate`/`make check`/`make test` as its Makefile defines them, plus `pytest tests/conformance` with the DSN set.

## Reproduction scripts (verified by the CTO at 16491ab; adapt the DSN to your PostgreSQL)
### repro_a2.py
```python
import psycopg2, tempfile, pathlib
from unittest import mock
from l9_graphite_memory.adapters import NullProjection, SQLiteRecordStore
from l9_graphite_memory.adapters.postgres_store import PostgresRecordStore
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.services import MemoryService

KV = "host=127.0.0.1 port=55432 user=postgres dbname=audit"


def run(l, f):
    try:
        print(l, "->", f())
    except Exception as e:
        print(l, "-> RAISES", type(e).__name__, str(e).splitlines()[0][:170])


req = lambda: MemoryWriteRequest(
    namespace="repo-a",
    content="fact one",
    provenance=Provenance(source="t"),
    evidence=(EvidenceRef(kind=EvidenceKind.EXPLICIT, description="t"),),
)
# L1-03 actor length
for t, p in ((149, 150), (150, 150), (200, 200)):
    s = MemoryService(
        SQLiteRecordStore(pathlib.Path(tempfile.mkdtemp()) / "m.db"), NullProjection()
    )
    s.initialize()
    pr = MemoryPrincipal(
        principal_id="p" * p,
        tenant_id="t" * t,
        read_namespaces=("repo-a",),
        write_namespaces=("repo-a",),
    )
    run(f"L1-03 actor len={t + p + 1}", lambda: s.write(pr, req()).status.value)
# L1-05 legacy outbox without lease columns
c = psycopg2.connect(KV)
c.autocommit = True
cur = c.cursor()
cur.execute(
    "DROP SCHEMA IF EXISTS legacy CASCADE; CREATE SCHEMA legacy; CREATE TABLE legacy.outbox_events (event_id TEXT PRIMARY KEY, event_type TEXT NOT NULL, aggregate_id TEXT NOT NULL, namespace TEXT NOT NULL, status TEXT NOT NULL, attempts INTEGER NOT NULL, next_attempt_at TIMESTAMPTZ NOT NULL, last_error TEXT, created_at TIMESTAMPTZ NOT NULL, delivered_at TIMESTAMPTZ, event_json TEXT NOT NULL)"
)
run(
    "L1-05 init over pre-lease outbox",
    lambda: (PostgresRecordStore(KV + " options=-csearch_path=legacy").initialize(), "ok")[1],
)
cur.execute("DROP SCHEMA IF EXISTS fresh CASCADE; CREATE SCHEMA fresh")
run(
    "L1-05 control fresh schema",
    lambda: (PostgresRecordStore(KV + " options=-csearch_path=fresh").initialize(), "ok")[1],
)
# L1-07 fixture expression with URI DSN
for base in ("postgresql://postgres@127.0.0.1:55432/audit", KV):

    def l7():
        st = PostgresRecordStore(f"{base} options=-csearch_path=fresh")
        st.initialize()
        return "connected"

    run(f"L1-07 base={base.split(':')[0]}", l7)
# L1-06 init count through build_runtime
from l9_graphite_memory import runtime
from l9_graphite_memory.config import MemorySettings

d = pathlib.Path(tempfile.mkdtemp())
calls = []
orig = SQLiteRecordStore.initialize


def spy(self, *a, **k):
    calls.append(1)
    return orig(self, *a, **k)


with mock.patch.object(SQLiteRecordStore, "initialize", spy):
    try:
        rt = runtime.build_runtime(
            MemorySettings(store_backend="sqlite", data_dir=d, database_path=d / "m.db")
        )
        print("L1-06 store.initialize calls via build_runtime ->", len(calls))
    except Exception as e:
        print("L1-06 build_runtime RAISES", type(e).__name__, str(e)[:200], "calls", len(calls))
```
### repro_a3.py
```python
import psycopg2, uuid, threading, tempfile, pathlib
from datetime import datetime, timezone
from l9_graphite_memory.adapters import NullProjection, SQLiteRecordStore
from l9_graphite_memory.adapters.postgres_store import PostgresRecordStore
from l9_graphite_memory.authz.policy import NamespacePolicy
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
)
from l9_graphite_memory.contracts.enums import AuthorizationAction
from l9_graphite_memory.services import MemoryService

KV = "host=127.0.0.1 port=55432 user=postgres dbname=audit"
adm = psycopg2.connect(KV)
adm.autocommit = True
A = adm.cursor()


def run(l, f):
    try:
        print(l, "->", f())
    except Exception as e:
        print(l, "-> RAISES", type(e).__name__, str(e).splitlines()[0][:160])


def schema():
    s = "a3_" + uuid.uuid4().hex[:8]
    A.execute(f"CREATE SCHEMA {s}")
    return s


ev = (EvidenceRef(kind=EvidenceKind.EXPLICIT, description="t"),)
W = lambda **k: MemoryWriteRequest(
    namespace="repo-a", provenance=Provenance(source="t"), evidence=ev, **k
)
# F03 downgrade: newer version recorded
s = schema()
st = PostgresRecordStore(KV + f" options=-csearch_path={s}")
st.initialize()
A.execute(f"INSERT INTO {s}.schema_migrations VALUES (10, now())")
st2 = PostgresRecordStore(KV + f" options=-csearch_path={s}")
run("F03 init when db at v10 > binary v9", lambda: (st2.initialize(), "initialized, no refusal")[1])
# F04 thread connections after close
s = schema()
st = PostgresRecordStore(KV + f" options=-csearch_path={s} application_name=f04probe")
st.initialize()


def touch():
    st.get_record(uuid.uuid4())


ts = [threading.Thread(target=touch) for _ in range(5)]
[t.start() for t in ts]
[t.join() for t in ts]
# threads ended; threading.local connections may linger until GC
st.close()
import gc

gc.collect()
A.execute("SELECT count(*) FROM pg_stat_activity WHERE application_name='f04probe'")
print("F04 live conns after close (worker threads exited) ->", A.fetchone()[0])
st = PostgresRecordStore(KV + f" options=-csearch_path={s} application_name=f04b")
st.initialize()
stop = threading.Event()
ready = threading.Barrier(6)


def worker():
    st.get_record(uuid.uuid4())
    ready.wait()
    stop.wait()


ts = [threading.Thread(target=worker) for _ in range(5)]
[t.start() for t in ts]
ready.wait()
st.close()
A.execute("SELECT count(*) FROM pg_stat_activity WHERE application_name='f04b'")
print("F04 live conns after close (worker threads alive) ->", A.fetchone()[0])
stop.set()
[t.join() for t in ts]
# F06 write-only supersede of archived record
svc = MemoryService(SQLiteRecordStore(pathlib.Path(tempfile.mkdtemp()) / "m.db"), NullProjection())
svc.initialize()
w = MemoryPrincipal(
    principal_id="w", tenant_id="t", read_namespaces=("repo-a",), write_namespaces=("repo-a",)
)
r1 = svc.write(w, W(content="old truth"))
run(
    "F06 write-only principal supersedes ACTIVE",
    lambda: svc.write(w, W(content="new truth", supersedes=(r1.record_id,))).status.value,
)
run(
    "F06 lifecycle table: WRITE-only may ACTIVE->SUPERSEDED via transition?",
    lambda: svc.namespace_policy.evaluate(w, AuthorizationAction.MAINTAIN, "repo-a").allowed,
)
# F12 denied writes persist receipts
s = schema()
st = PostgresRecordStore(KV + f" options=-csearch_path={s}")
svc = MemoryService(st, NullProjection())
svc.initialize()
nobody = MemoryPrincipal(principal_id="x", tenant_id="t", read_namespaces=(), write_namespaces=())
for _ in range(50):
    svc.write(nobody, W(content="spam"))
A.execute(f"SELECT count(*) FROM {s}.operation_receipts")
print("F12 receipt rows after 50 denied writes ->", A.fetchone()[0])
# F14 glob spans separators
p = NamespacePolicy()
g = MemoryPrincipal(
    principal_id="g", tenant_id="t", read_namespaces=("team-*",), write_namespaces=("team-*",)
)
for ns in ("team-a", "team-a/secret", "team-a:other", "team-[x]"):
    run(
        f"F14 grant team-* write {ns!r}",
        lambda: p.evaluate(g, AuthorizationAction.WRITE, ns).allowed,
    )
```
### repro_a3_f01.py
```python
import psycopg2, tempfile, pathlib, uuid
from l9_graphite_memory.adapters import NullProjection, SQLiteRecordStore, InMemoryRecordStore
from l9_graphite_memory.adapters.postgres_store import PostgresRecordStore
from l9_graphite_memory.contracts import (
    EvidenceKind,
    EvidenceRef,
    MemoryPrincipal,
    MemoryWriteRequest,
    Provenance,
    MemorySearchRequest,
)
from l9_graphite_memory.services import MemoryService

KV = "host=127.0.0.1 port=55432 user=postgres dbname=audit"


def pg():
    s = "f01_" + uuid.uuid4().hex[:8]
    c = psycopg2.connect(KV)
    c.autocommit = True
    c.cursor().execute(f"CREATE SCHEMA {s}")
    return PostgresRecordStore(KV + f" options=-csearch_path={s}")


P = MemoryPrincipal(
    principal_id="a", tenant_id="t", read_namespaces=("repo-a",), write_namespaces=("repo-a",)
)
ev = (EvidenceRef(kind=EvidenceKind.EXPLICIT, description="t"),)
for name, st in (
    ("postgres", pg()),
    ("sqlite", SQLiteRecordStore(pathlib.Path(tempfile.mkdtemp()) / "m.db")),
    ("memory", InMemoryRecordStore()),
):
    s = MemoryService(st, NullProjection())
    s.initialize()
    s.write(
        P,
        MemoryWriteRequest(
            namespace="repo-a",
            content="capsule zebra continuation",
            tags=("session_continuation",),
            provenance=Provenance(source="t"),
            evidence=ev,
        ),
    )
    for i in (0, 401):
        if i:
            for j in range(401):
                s.write(
                    P,
                    MemoryWriteRequest(
                        namespace="repo-a",
                        content=f"noise {j}",
                        provenance=Provenance(source="t"),
                        evidence=ev,
                    ),
                )
        r = s.search(
            P,
            MemorySearchRequest(
                namespaces=("repo-a",), query="zebra", tags=("session_continuation",)
            ),
        )
        hits = r.hits
        print(name, "newer noise", i, "-> hits", len(hits), "warnings", getattr(r, "warnings", ()))
```
