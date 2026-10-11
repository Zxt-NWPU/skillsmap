import copy
import hashlib
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evaluation"))

from body_evidence import (
    build_claim_segment_locators,
    detect_material_conflicts,
    extract_body_snapshot,
    load_existing_source_bundle,
    validate_body_locator,
    verify_material_snapshot,
)


class BodyEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.html = (b"<html><head><title>Summary title</title><script>secretText</script></head>"
                     b"<body><h1>Python lists</h1><p>Lists store ordered values.</p>"
                     b"<p>Dictionary keys map to values.</p></body></html>")
        self.material, self.manifest = extract_body_snapshot(
            source_id="py-lists", source_title="Python Data Structures",
            requested_url="https://docs.python.org/3/tutorial/datastructures.html",
            final_url="https://docs.python.org/3/tutorial/datastructures.html",
            fetched_at="2026-10-11T00:00:00Z", raw_body=self.html,
        )

    def test_snapshot_has_stable_body_segments_and_excludes_script_text(self):
        again, second_manifest = extract_body_snapshot(
            source_id="py-lists", source_title="Python Data Structures",
            requested_url=self.material["source_ref"]["url"],
            final_url=self.material["source_ref"]["url"],
            fetched_at="2026-10-12T00:00:00Z", raw_body=self.html,
        )
        self.assertNotIn("secretText", self.material["text"])
        self.assertNotIn("Summary title", self.material["text"])
        self.assertEqual([s["segment_id"] for s in self.manifest["segments"]],
                         [s["segment_id"] for s in second_manifest["segments"]])
        self.assertEqual(verify_material_snapshot(again, second_manifest)["status"],
                         "verified_body_snapshot")

    def test_locator_is_bound_to_exact_half_open_unicode_body_offsets(self):
        segment = self.manifest["segments"][1]
        result = validate_body_locator(self.material, self.manifest, {
            "source_id": "py-lists", "segment_id": segment["segment_id"],
            "start": segment["start"], "end": segment["end"], "quote": segment["text"],
        })
        self.assertEqual(result["status"], "bound_to_exact_body")
        self.assertEqual(result["semantic_support"], "not_assessed")

    def test_missing_summary_changed_body_and_changed_snapshot_are_blocked(self):
        self.assertIn("missing_body", verify_material_snapshot(None, self.manifest)["blockers"])
        summary = {**self.material, "read_status": "summary_only"}
        self.assertIn("body_not_fully_read", verify_material_snapshot(summary, self.manifest)["blockers"])
        changed = {**self.material, "text": self.material["text"] + " changed"}
        self.assertIn("body_content_changed", verify_material_snapshot(changed, self.manifest)["blockers"])
        damaged = copy.deepcopy(self.manifest)
        damaged["segments"][0]["end"] = len(self.material["text"]) + 1
        self.assertIn("segment_offset_out_of_bounds",
                      verify_material_snapshot(self.material, damaged)["blockers"])

    def test_out_of_bounds_quote_mismatch_and_wrong_source_are_blocked(self):
        segment = self.manifest["segments"][1]
        base = {"segment_id": segment["segment_id"], "start": segment["start"],
                "end": segment["end"], "quote": segment["text"]}
        self.assertIn("citation_offset_out_of_bounds", validate_body_locator(
            self.material, self.manifest, {**base, "source_id": "py-lists", "end": 99999})["blockers"])
        self.assertIn("citation_quote_mismatch", validate_body_locator(
            self.material, self.manifest, {**base, "source_id": "py-lists", "quote": "wrong"})["blockers"])
        self.assertIn("citation_source_outside_material", validate_body_locator(
            self.material, self.manifest, {**base, "source_id": "other"})["blockers"])

    def test_conflicting_materials_are_reported(self):
        changed = {**copy.deepcopy(self.material), "text": "different body"}
        self.assertEqual(detect_material_conflicts([self.material, changed]), [
            {"source_id": "py-lists", "reason": "conflicting_materials"}
        ])

    def test_claim_locator_candidates_are_navigation_only_and_missing_match_blocks(self):
        package = {"claims": [
            {"claim_id": "node:n1:scope", "claim_type": "node_scope_and_depth",
             "content": {"title": "Python lists"}, "source_refs": ["py-lists"]},
            {"claim_id": "node:n2:scope", "claim_type": "node_scope_and_depth",
             "content": {"title": "asynchronous GPU kernels"}, "source_refs": ["py-lists"]},
        ]}
        candidate = {"nodes": [], "operations": []}
        index = build_claim_segment_locators(package, [self.material], [self.manifest], candidate)
        self.assertFalse(index["material_support_certified"])
        self.assertEqual(index["semantic_decisions_created"], 0)
        first, second = index["claims"]
        self.assertTrue(first["locator_candidates"])
        self.assertTrue(first["locator_candidates"][0]["locator_only"])
        self.assertEqual(first["semantic_decision"], "pending")
        self.assertIn("no_corresponding_body_segment", second["blocking_reasons"][0])

    def test_legacy_snapshot_can_navigate_but_cannot_pass_origin_validation(self):
        manifest = copy.deepcopy(self.manifest)
        manifest["final_url_verified"] = False
        manifest["historical_final_url_status"] = "not_recorded_in_original_acceptance"
        package = {"claims": [{"claim_id": "node:n1:scope", "claim_type": "node_scope_and_depth",
                    "content": {"title": "Python lists"}, "source_refs": ["py-lists"]}]}
        index = build_claim_segment_locators(package, [self.material], [manifest], {"nodes": [], "operations": []})
        claim = index["claims"][0]
        self.assertEqual(index["status"], "ready_with_source_origin_pending")
        self.assertTrue(claim["locator_candidates"])
        self.assertTrue(claim["locator_candidates"][0]["source_url_confirmation_required"])
        self.assertIn("historical_final_url_not_recorded", claim["blocking_reasons"][0])
        self.assertEqual(validate_body_locator(self.material, manifest, claim["locator_candidates"][0])["status"],
                         "blocked")

    def test_existing_raw_snapshot_checks_hash_and_keeps_redirect_uncertainty(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            raw = b"<html><head><title>Title only</title></head><body><p>Full body evidence.</p></body></html>"
            (folder / "py-lists.html").write_bytes(raw)
            source_url = "https://docs.python.org/3/tutorial/datastructures.html"
            materials = [{"source_ref": {"source_id": "py-lists", "url": source_url,
                         "title": "Python Data Structures", "verification_status": "reachable",
                         "checked_at": "2026-10-09T09:25:52.211383+00:00"},
                         "text": "legacy parser output", "read_status": "full"}]
            metadata = [{"source_id": "py-lists", "url": source_url,
                         "title": "Python Data Structures", "sha256": hashlib.sha256(raw).hexdigest(),
                         "snapshot_complete": True}]
            (folder / "materials.json").write_text(json.dumps(materials), encoding="utf-8")
            (folder / "sources.json").write_text(json.dumps(metadata), encoding="utf-8")
            bundle = load_existing_source_bundle(folder, expected_sources={"py-lists": source_url})
            material = bundle["materials"][0]
            manifest = bundle["body_evidence"]["source_snapshots"][0]
            self.assertEqual(material["text"], "Full body evidence.")
            self.assertEqual(manifest["raw_content_sha256"], hashlib.sha256(raw).hexdigest())
            self.assertTrue(manifest["raw_body_available"])
            self.assertFalse(manifest["final_url_verified"])
            self.assertTrue(bundle["body_evidence"]["source_origin_review_required"])
            self.assertEqual(verify_material_snapshot(material, manifest)["blockers"],
                             ["historical_final_url_not_recorded"])

            metadata[0]["sha256"] = "0" * 64
            (folder / "sources.json").write_text(json.dumps(metadata), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "recorded acquisition hash"):
                load_existing_source_bundle(folder, expected_sources={"py-lists": source_url})


if __name__ == "__main__":
    unittest.main()
