# Lane MEM-CONSUMPTION-WITNESS — prove a fresh session and plan prefetch retrieve tonight's records

Brief-SHA256: b0f28c7f485a95de884c0b7f1fdb5f45dc046a552be0766cbbc7b5690f00a47a (SHA-256 of the brief block below, from its first line to its last, with a trailing newline)

## Brief (verbatim)

<!-- brief:begin -->
CTO ASSIGN MEM-CONSUMPTION-WITNESS (master M-ASN-MEM-263 (1)). This lane produces activation evidence only, against hosted 3.4.8: no release, deploy or feature.
Goal: prove that a real record written tonight is retrieved by a fresh session's hydrate AND by the plan-prefetch path. That is the "retrieval changes the next decision" proof.
1. Pick target records written tonight in namespace cursor-governance, e.g. 6cc56a74… or c1f4aa8e…; resolve the full ids with memory_search or memory_list. Also use your own 17b1bd30 in l9-graphiti-memory.
2. Fresh-session hydrate: use memory_hydrate with a task phrased the way a real next session would phrase it (not quoting the record), over namespaces cursor-governance and l9-graphiti-memory, with a token_budget large enough not to drop it (your finding 2). Record the receipt, served vs dropped ids, latency, and whether each target is served.
3. Plan-prefetch path: find the governance code that performs plan prefetch (Cursor-Governance; grep L9_PLAN_MEMORY_PREFETCH or plan_memory_prefetch under ops/). Run that exact path read-only from your session for a realistic plan task. Record what it returns and whether the target records appear. If it can only run via the hook lane, run its dry or diagnostic form, or mark it UNKNOWN with the reason.
4. Record the TLS session count, i.e. the number of connector calls / new HTTPS sessions, where observable; else UNKNOWN.
5. Decision delta: state concretely which decision the retrieved record would change for the next task, citing the record content. If none, say so honestly.
Publish docs/campaigns/mem-conv-12-10/evidence/CONSUMPTION-WITNESS-<UTC>.md as a docs-only PR from a fresh worktree off origin/main with `PR_REMEDIATE=1 make pr`. Spec file: docs/campaigns/mem-conv-12-10/lanes/MEM-CONSUMPTION-WITNESS.md. Never paste tokens. Report `ready-to-merge #<n> <head>`.
<!-- brief:end -->

## Result

Hosted 3.4.8 only. Evidence: [CONSUMPTION-WITNESS-20261212T060000Z.md](../evidence/CONSUMPTION-WITNESS-20261212T060000Z.md).

- **06:00Z run: BLOCKED.** Authenticated connector calls timed out.
- **Single-namespace hydrate, re-run 14:51Z after the restart: DEMONSTRATED for two of the three targets.** `c1f4aa8e` and `17b1bd30` were served. Each request named one namespace, and its task was sent after the session had read the targets.
- **The hydrate step 2 asks for: NOT DEMONSTRATED.** One request over both namespaces at budget 8000 never completed, in either run. The full served id lists of the two completed hydrates, and the 25 ids the first one dropped, were not kept.
- **Plan prefetch: NOT DEMONSTRATED.** Hosted 3.4.8 refuses the whole request over `l9-workspace`.
- **3.4.10: NOT DEMONSTRATED.** No re-run on that release is recorded in this repository.
