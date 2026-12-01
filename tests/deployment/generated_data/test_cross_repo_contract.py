# L9_META
#   l9_schema: 1
#   repo: Quantum-L9/l9-graphiti-memory
#   path: tests/deployment/generated_data/test_cross_repo_contract.py
#   layer: test
#   owner: memory-control-plane
#   status: active
#   version: 2.3.0
#   updated: 2026-12-01

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[3]
DEPLOYMENT = ROOT / "deployment" / "generated-data"
VERIFIER = DEPLOYMENT / "verify_cross_repo_contract.py"


def locate_cursor() -> Path | None:
    candidates = [
        os.environ.get("CURSOR_GOVERNANCE_ROOT"),
        ROOT.parent / "Cursor-Governance",
        ROOT.parent / "cursor-governance",
        ROOT.parent.parent / "Cursor-Governance",
        ROOT.parent.parent / "cursor-governance",
    ]

    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).resolve()
        if (
            path / "environment/agents/generated-data" / "adapters" / "graphiti_memory.py"
        ).is_file():
            return path
    return None


class CrossRepositoryContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.cursor = locate_cursor()
        if cls.cursor is None:
            raise unittest.SkipTest("Cursor-Governance checkout unavailable")

    def test_actual_producer_contract_is_compatible(
        self,
    ) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(VERIFIER),
                "--cursor-root",
                str(self.cursor),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )

        self.assertEqual(
            completed.returncode,
            0,
            completed.stderr or completed.stdout,
        )

        result = json.loads(completed.stdout)
        self.assertTrue(result["compatible"])
        self.assertFalse(result["differences"])
        self.assertNotEqual(
            result["cursor_governance_sha"],
            "unknown",
        )
        self.assertNotEqual(
            result["graphiti_sha"],
            "unknown",
        )

    def test_all_producer_files_are_hashed(self) -> None:
        completed = subprocess.run(
            [
                sys.executable,
                str(VERIFIER),
                "--cursor-root",
                str(self.cursor),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        self.assertEqual(
            completed.returncode,
            0,
            completed.stderr,
        )
        result = json.loads(completed.stdout)

        self.assertEqual(
            set(result["producer_files"]),
            {
                "candidate",
                "query",
                "reuse",
                "invalidation",
            },
        )

        for value in result["producer_files"].values():
            self.assertEqual(
                len(value["sha256"]),
                64,
            )

    def test_fixtures_use_supported_values(self) -> None:
        manifest = __import__("yaml").safe_load(
            (DEPLOYMENT / "capability-manifest.yaml").read_text(encoding="utf-8")
        )
        candidate = json.loads(
            (DEPLOYMENT / "fixtures" / "governed-candidate.json").read_text(encoding="utf-8")
        )
        reuse = json.loads(
            (DEPLOYMENT / "fixtures" / "reuse-event.json").read_text(encoding="utf-8")
        )
        invalidation = json.loads(
            (DEPLOYMENT / "fixtures" / "path-invalidation.json").read_text(encoding="utf-8")
        )

        self.assertIn(
            candidate["knowledge"]["primary_class"],
            manifest["candidate_ingress"]["supported_classes"],
        )
        self.assertIn(
            reuse["outcome"],
            manifest["reuse"]["supported_outcomes"],
        )
        self.assertIn(
            invalidation["event_type"],
            manifest["invalidation"]["supported_event_types"],
        )

    def test_candidate_preserves_advisory_boundary(
        self,
    ) -> None:
        candidate = json.loads(
            (DEPLOYMENT / "fixtures" / "governed-candidate.json").read_text(encoding="utf-8")
        )
        governance = candidate["governance"]
        self.assertEqual(
            governance["authority_class"],
            "advisory",
        )
        self.assertEqual(
            governance["route"],
            "memory",
        )
        self.assertEqual(
            governance["promotion_decision"],
            "promote",
        )
        self.assertFalse(governance["may_override_repository_state"])
        self.assertFalse(governance["may_override_canonical_authority"])


def _write_strings(path: Path, values: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"VALUES = {sorted(values)!r}\n", encoding="utf-8")


class OtherProducerClassTests(unittest.TestCase):
    """D20: only the declared ``other_producer_classes`` are exempt.

    A synthetic Cursor-Governance checkout whose generated-data producer names
    every supported class except ``session_continuation`` stands in for the
    real one, so both directions run without a sibling checkout.
    """

    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.cursor = self.root / "cursor"
        self.manifest = yaml.safe_load(
            (DEPLOYMENT / "capability-manifest.yaml").read_text(encoding="utf-8")
        )
        ingress = self.manifest["candidate_ingress"]
        agent = self.cursor / "environment/agents/generated-data"
        _write_strings(
            agent / "adapters" / "graphiti_memory.py",
            [c for c in ingress["supported_classes"] if c != "session_continuation"],
        )
        _write_strings(agent / "retrieval" / "context_query.py", ["query"])
        _write_strings(
            agent / "retrieval" / "reuse_recorder.py",
            list(self.manifest["reuse"]["supported_outcomes"]),
        )
        _write_strings(
            agent / "invalidation" / "repository_event_bridge.py", ["repository_path_changed"]
        )
        _write_strings(self.cursor / "ops/memory/session_contracts.py", ["session_continuation"])

    def verify(self, manifest: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
        path = self.root / "manifest.yaml"
        path.write_text(yaml.safe_dump(manifest or self.manifest), encoding="utf-8")
        completed = subprocess.run(
            [
                sys.executable,
                str(VERIFIER),
                "--cursor-root",
                str(self.cursor),
                "--manifest",
                str(path),
            ],
            capture_output=True,
            text=True,
            check=False,
            timeout=30,
        )
        return completed.returncode, json.loads(completed.stdout)

    def test_declared_class_passes_without_the_generated_data_producer(self) -> None:
        self.assertEqual(
            self.manifest["candidate_ingress"]["other_producer_classes"],
            {"session_continuation": "cursor-governance/ops/memory/session_contracts.py"},
        )
        code, result = self.verify()
        self.assertEqual(code, 0, result["differences"])
        self.assertEqual(result["observed"]["other_producer_classes"], ["session_continuation"])
        self.assertNotIn("session_continuation", result["observed"]["producer_supported_classes"])
        self.assertEqual(set(result["other_producer_files"]), {"session_continuation"})

    def test_undeclared_class_missing_from_producer_still_fails(self) -> None:
        manifest = json.loads(json.dumps(self.manifest))
        del manifest["candidate_ingress"]["other_producer_classes"]
        code, result = self.verify(manifest)
        self.assertEqual(code, 1)
        self.assertIn(
            "Producer adapter does not expose expected classes: session_continuation",
            result["differences"],
        )

    def test_declaration_exempts_only_the_declared_class(self) -> None:
        _write_strings(
            self.cursor / "environment/agents/generated-data/adapters/graphiti_memory.py",
            ["repository_fact"],
        )
        code, result = self.verify()
        self.assertEqual(code, 1)
        missing = next(d for d in result["differences"] if d.startswith("Producer adapter"))
        self.assertNotIn("session_continuation", missing)
        self.assertIn("dependency_finding", missing)

    def test_declared_producer_that_does_not_name_the_class_fails(self) -> None:
        _write_strings(self.cursor / "ops/memory/session_contracts.py", ["something_else"])
        code, result = self.verify()
        self.assertEqual(code, 1)
        self.assertTrue(
            any("does not name it" in d for d in result["differences"]), result["differences"]
        )
        self.assertTrue(any("session_continuation" in d for d in result["differences"]))

    def test_declared_producer_file_must_exist_inside_the_checkout(self) -> None:
        for producer in (
            "cursor-governance/ops/memory/absent.py",
            "cursor-governance/../outside.py",
            "ops/memory/session_contracts.py",
        ):
            manifest = json.loads(json.dumps(self.manifest))
            manifest["candidate_ingress"]["other_producer_classes"] = {
                "session_continuation": producer
            }
            code, result = self.verify(manifest)
            self.assertEqual(code, 1, producer)
            self.assertEqual(result["observed"]["other_producer_classes"], [], producer)

    def test_declared_class_must_be_supported(self) -> None:
        manifest = json.loads(json.dumps(self.manifest))
        manifest["candidate_ingress"]["other_producer_classes"]["policy_candidate"] = (
            "cursor-governance/ops/memory/session_contracts.py"
        )
        code, result = self.verify(manifest)
        self.assertEqual(code, 1)
        self.assertIn(
            "Other-producer class is not a supported class: policy_candidate",
            result["differences"],
        )

    def test_malformed_declaration_fails_closed(self) -> None:
        manifest = json.loads(json.dumps(self.manifest))
        manifest["candidate_ingress"]["other_producer_classes"] = ["session_continuation"]
        code, result = self.verify(manifest)
        self.assertEqual(code, 1)
        self.assertEqual(result["observed"]["other_producer_classes"], [])


if __name__ == "__main__":
    unittest.main()
