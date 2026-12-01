# L2 Extraction — Focused P1 Audit (L2-EXT-001 line coordinates, L2-EXT-002 assertion grounding)

| Item | Value |
|---|---|
| Repository | Quantum-L9/l9-graphiti-memory |
| Revision | 16491abad7e52f7d84f5a97c56101c314750d7cc (== origin/main at audit time, 2026-11-22) |
| Mode | Diagnosis only. No repository writes, no commits, no pushes. Repro ran in a disposable copy (/tmp/scratch). |
| Governing contract | docs/adr/ADR-048-atomic-extraction-and-evidence-binding.md:29 — "Every distillation run produces atomic candidates with an exact source digest and source range." |
| Verdict | Both P1 defects RUNTIME-REPRODUCED (in-memory and SQLite stores). Extraction correctness sign-off: BLOCKED. |

This supersedes the earlier Layer 2 entries for these two findings: line ranges were `UNKNOWN` and were not reproduced at runtime. Both now have line-cited source evidence and executed failing cases.

---

## L2-EXT-001 — Deterministic extractor emits wrong physical source lines (P1, reproduced)

### Source evidence
`src/l9_graphite_memory/extraction/atomic.py`
- L31 `_SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")`. Both alternatives consume the separator, including every newline it contains.
- L110–116 `DeterministicAtomicExtractor.extract`:
  ```
  110 line_cursor = 1
  111 for raw in _SENTENCE.split(text):
  113     line_count = max(1, raw.count("\n") + 1)
  114     start_line = line_cursor
  115     end_line = line_cursor + line_count - 1
  116     line_cursor = end_line + 1
  ```

### Root cause (precise)
`re.split` drops the separators, so `raw` never contains `\n`. That makes L113 always evaluate to `1`. The cursor then advances by exactly one line per fragment, whatever the real newline count. Coordinates come from the fragment ordinal, not from the input's offsets. There are three error modes:
1. Over-count: several sentences on one physical line get consecutive line numbers. The last one can point past the end of the input.
2. Under-count: blank lines (`\n\n+`) and sentence-final whitespace that spans newlines (`.\s+` consuming `\n\n`) collapse to one line step.
3. Leading blank lines: `\n+` at offset 0 yields one empty fragment, i.e. one step, whatever the newline count.

When over-count and under-count errors offset each other, a coordinate can come out right by accident (C6 "Projections are advisory."). Inspecting a few cases cannot prove correctness.

### Runtime reproduction (repro_line_coordinates.py → repro_line_coordinates.out.json)
Grounding is checked with the repo's own provider-path rule (atomic.py L171–175: in bounds, and content contained in the declared lines). **7 of 18 candidates fail.**

| Case | Candidate | Declared | Physical | Result |
|---|---|---|---|---|
| C1 same line | Workers require receipts. | 2–2 | 1 | BAD + out of bounds (1-line input) |
| C2 blank line | Workers require receipts. | 2–2 | 3 | BAD |
| C4 leading blanks | Service uses PostgreSQL. | 2–2 | 3 | BAD |
| C6 markdown | The ledger is canonical. | 2–2 | 3 | BAD |
| C6 markdown | - Workers require receipts. | 4–4 | 5 | BAD |
| C6 markdown | - Operators prefer typed receipts. | 5–5 | 6 | BAD |
| C8 CRLF | Workers require receipts. | 2–2 | 3 | BAD |
| C3, C5, C7 | all | — | — | correct |

C7 is the existing test's input (`tests/unit/test_atomic_extraction.py:40`). It uses exactly one sentence per line, the only shape the algorithm handles, which is why the suite passes.

### Persistence (reproduced)
`SourceDistiller.distill_text` copies `candidate.source_range` into `Provenance.source_range` (distiller.py L85) and `evidence` (L91). Admission never checks the range against the source: `rg source_range src/.../admission` finds no matches. Results:
- InMemoryRecordStore: persisted `Workers require receipts.` with provenance/evidence lines (2, 2) for a 1-line source (pytest_l2_ext_001.txt, test_persisted_evidence_carries_physical_range).
- SQLiteRecordStore: same result, `('Workers require receipts.', 2, 2)` (sqlite_probe.txt).
- PostgreSQL: NOT executed. No server available. postgres_store.py stores the value passed in, and nothing in that path recomputes coordinates.

Reachable from both public surfaces: `cli.py:559` and `mcp_tools.py:1136` → `SourceDistiller.distill_path`, which uses the deterministic extractor by default (distiller.py L61).

### Second-order defect: fixing coordinates re-keys records (reproduced)
The distill idempotency key includes the line numbers (distiller.py L95–99: `distill:{ns}:{digest}:{start}:{end}:{content}`). Write dedup uses only that key (memory_service.py L362–376 `find_by_idempotency`). After a correct coordinate fix, redistilling the same source gives:
`first ['admitted','admitted']  second ['duplicate','admitted']  workers_ranges [(1,1),(2,2)]`
(pytest_l2_ext_001_reidentification.txt). The stale wrongly-located record stays active next to the corrected one. Any remediation must handle existing distilled records, either by migrating them or by defining a key that does not depend on coordinates. Otherwise the fix itself creates canonical duplicates.

### Adjacent observation (not P1, coordinates correct)
`\n+` splits hard-wrapped sentences (C5): `"The memory service uses"` and `"PostgreSQL for canonical records."` become separate "atomic" candidates. The second has no subject. This is a segmentation and atomicity defect, separate from coordinates (P2 candidate). It is recorded here so a coordinate fix is not mistaken for a full fix.

### Smallest correct remediation (reference only, not applied)
Derive coordinates from match offsets in the untouched input: iterate `_SENTENCE.finditer`, map each fragment's stripped start/end offsets to lines with a line-start table matching `str.splitlines()` (`\n`, `\r\n`, `\r`). Optionally populate `SourceRange.start_offset/end_offset` (contracts/evidence.py L29–30). reference_offset_extractor.py implements this. It passes the grounding check on all 8 cases (0 failures) and keeps the regex, digests and every other field unchanged.

---

## L2-EXT-002 — Provider structured assertion is not grounded in evidence (P1, reproduced, escalated)

### Source evidence
`src/l9_graphite_memory/extraction/atomic.py`
- L173–178: `content` must appear in the declared excerpt. This is the only grounding check.
- L181–184: `assertion = MemoryAssertion.model_validate(assertion_data) if assertion_data else None`. Only the schema is validated. Nothing ties it to `content` or the excerpt.
- L190: the assertion is attached to the candidate. distiller.py L80 forwards it, and memory_service.py L421 persists it.

### Runtime reproduction (pytest_l2_ext_002.txt)
Source `Service uses PostgreSQL`, provider assertion `{Service, uses, MongoDB}`:
- Extractor accepts it (test 1 fails).
- Canonical record persists `{'subject':'Service','predicate':'uses','object':'MongoDB'}` (test 2 fails).

### Escalation: ungrounded assertion drives lifecycle (reproduced, planned only)
`maintenance/planner.py` L72–87 keys records by assertion `(subject, predicate)`. L264–313 emits SUPERSEDE for the earlier record when the later one has a different object. I distilled a correct deterministic record ("Service uses PostgreSQL.") and then the provider record. `MaintenancePlanner.plan(..., operations=[SUPERSEDE])` produced:
`"service uses changed from 'postgresql' to 'mongodb'; the earlier record is superseded"` (test 3 fails).
So an assertion with no evidence can propose superseding a correct record grounded in its source. I generated the plan but did not apply it through `MaintenanceService.run`. Execution-time gates in maintenance/service.py were not tested in this pass.

Other consumers of the ungrounded assertion: retrieval ranking tokens (retrieval/ranking.py L87–96), the Graphiti projection payload (adapters/graphiti_projection.py L141), and the consent subject binding for IDENTITY/PREFERENCE classes (admission/engine.py L87, L93–98: `subject_id = request.assertion.subject`). Through the last one, a provider-chosen subject decides which consent subject is checked. That consent path was not exercised here.

### Smallest correct remediation (not applied)
In `EvidenceBoundProviderExtractor.extract`, either discard the provider assertion and derive it with `DeterministicAtomicExtractor._assertion(content)` (L94–104), or reject the candidate when the provider assertion does not equal the derived one. Do not add an LLM entailment dependency.

---

## Validation executed
| Run | Result |
|---|---|
| tests/unit/test_atomic_extraction.py (existing) | 2 passed |
| tests/integration/test_distillation_profiles_sdk.py (existing) | 2 passed |
| test_l2_ext_001_line_coordinates.py | 6 failed (expected at this revision) |
| test_l2_ext_001_reidentification.py | 2 passed (proves duplicate-on-fix) |
| test_l2_ext_001_sqlite_probe.py | wrong range persisted in SQLite |
| test_l2_ext_002_assertion_grounding.py | 3 failed (expected at this revision) |
| tests/unit baseline (3 modules not collected: missing `jsonschema`/extras) | 1307 passed, 14 failed, 35 skipped. The failures are in active_memory_runtime, graph_intelligence_factory, graph_public_surfaces and secret_disclosure, all outside extraction. |

## Coverage limits
- PostgreSQL, Neo4j and Graphiti were not executed. Persistence was proven on the in-memory and SQLite stores only.
- SUPERSEDE was planned, not applied. The consent-subject path was not exercised.
- Python 3.14.8 venv with the base install (no [server] extras). The 14 baseline failures were not investigated because they are out of scope.
- L2-EXT-003 (dry-run written_count, P2) is out of scope for this focused pass and unchanged.
