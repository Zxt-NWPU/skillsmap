"""Stable, non-judging locators for locally captured official source bodies.

This module validates snapshot identity and offsets only. Its lexical segment
ranking is a navigation aid for a human reviewer; it never marks a claim as
supported or semantically correct.
"""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
from html.parser import HTMLParser
import json
import re
from pathlib import Path
from typing import Any, Mapping


_BLOCK_TAGS = {
    "address", "article", "blockquote", "dd", "div", "dl", "dt", "figcaption",
    "figure", "h1", "h2", "h3", "h4", "h5", "h6", "li", "main", "p",
    "pre", "section", "table", "tr", "td", "th", "ul", "ol",
}
_IGNORED_TAGS = {"head", "title", "script", "style", "noscript", "template", "svg"}
_WORD = re.compile(r"[a-z][a-z0-9_.+#-]{1,}", re.IGNORECASE)
_CJK = re.compile(r"[\u3400-\u9fff]+")
_STOP = {"scope", "coverage", "description", "title", "node", "edge", "kind", "depth", "context"}


class _BodyParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.current: list[str] = []
        self.spans: list[tuple[int, int, str]] = []
        self.ignore_depth = 0
        self.length = 0

    def flush(self):
        text = " ".join(" ".join(self.current).split())
        self.current.clear()
        if not text:
            return
        start = self.length + (1 if self.parts else 0)
        self.parts.append(text)
        self.spans.append((start, start + len(text), text))
        self.length = start + len(text)

    def handle_starttag(self, tag, attrs):
        if tag in _IGNORED_TAGS:
            self.ignore_depth += 1
        elif not self.ignore_depth and (tag in _BLOCK_TAGS or tag == "br"):
            self.flush()

    def handle_endtag(self, tag):
        if tag in _IGNORED_TAGS:
            self.ignore_depth = max(0, self.ignore_depth - 1)
        elif not self.ignore_depth and tag in _BLOCK_TAGS:
            self.flush()

    def handle_data(self, data):
        if not self.ignore_depth and data and data.strip():
            self.current.append(data.strip())


def extract_body_snapshot(
    *, source_id: str, source_title: str, requested_url: str, final_url: str, fetched_at: str,
    raw_body: bytes, content_type: str = "text/html",
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return contract-shaped material plus a private body/paragraph manifest."""
    if not all(isinstance(value, str) and value.strip() for value in
               (source_id, source_title, requested_url, final_url, fetched_at)):
        raise ValueError("source identity, URLs and fetch time are required")
    if requested_url != final_url:
        raise ValueError("redirected source bodies are not accepted")
    if not isinstance(raw_body, bytes) or not raw_body:
        raise ValueError("source response body is empty or not bytes")
    if len(raw_body) > 2_000_000:
        raise ValueError("source exceeds bounded snapshot size")
    try:
        decoded = raw_body.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ValueError("source body is not UTF-8") from error

    parser = _BodyParser()
    parser.feed(decoded)
    parser.close()
    parser.flush()
    visible_text = "\n".join(parser.parts)
    if not visible_text.strip():
        raise ValueError("source body has no visible text")

    occurrences: dict[str, int] = defaultdict(int)
    segments = []
    for start, end, text in parser.spans:
        digest = sha256(text.encode("utf-8")).hexdigest()
        occurrence = occurrences[digest]
        occurrences[digest] += 1
        stable_id = "seg-" + sha256(
            f"{source_id}\0{digest}\0{occurrence}".encode("utf-8")
        ).hexdigest()[:24]
        segments.append({"segment_id": stable_id, "occurrence": occurrence,
                         "start": start, "end": end, "text": text})

    raw_hash = sha256(raw_body).hexdigest()
    text_hash = sha256(visible_text.encode("utf-8")).hexdigest()
    material = {
        "source_ref": {
            "source_id": source_id,
            "url": requested_url,
            "title": source_title,
            "verification_status": "reachable",
            "checked_at": fetched_at,
        },
        "text": visible_text,
        "read_status": "full",
    }
    manifest = {
        "source_id": source_id,
        "source_title": source_title,
        "requested_url": requested_url,
        "final_url": final_url,
        "final_url_verified": True,
        "fetched_at": fetched_at,
        "read_status": "full",
        "content_type": content_type,
        "raw_content_sha256": raw_hash,
        "raw_body_available": True,
        "body_text_sha256": text_hash,
        "body_characters": len(visible_text),
        "segment_method": "visible-html-blocks-v1",
        "segments": segments,
    }
    return material, manifest


def verify_material_snapshot(material: Any, manifest: Any) -> dict[str, Any]:
    """Check body presence, immutable hashes, and exact Unicode offset bounds."""
    blockers: list[str] = []
    if not isinstance(material, Mapping):
        return {"status": "blocked", "blockers": ["missing_body"]}
    if material.get("read_status") != "full" or not isinstance(material.get("text"), str):
        blockers.append("body_not_fully_read")
        text = ""
    else:
        text = material["text"]
        if not text.strip():
            blockers.append("missing_body")
    if not isinstance(manifest, Mapping):
        return {"status": "blocked", "blockers": blockers + ["missing_body_snapshot_manifest"]}
    source = material.get("source_ref")
    if not isinstance(source, Mapping) or source.get("source_id") != manifest.get("source_id"):
        blockers.append("source_identity_mismatch")
    if source and source.get("url") != manifest.get("requested_url"):
        blockers.append("source_url_mismatch")
    if source and source.get("title") != manifest.get("source_title"):
        blockers.append("source_title_mismatch")
    if source and source.get("checked_at") != manifest.get("fetched_at"):
        blockers.append("source_snapshot_time_mismatch")
    if manifest.get("final_url") != manifest.get("requested_url"):
        blockers.append("redirected_source_not_accepted")
    if manifest.get("final_url_verified") is False:
        blockers.append("historical_final_url_not_recorded")
    if text and sha256(text.encode("utf-8")).hexdigest() != manifest.get("body_text_sha256"):
        blockers.append("body_content_changed")
    segments = manifest.get("segments")
    if not isinstance(segments, list) or not segments:
        blockers.append("no_body_segments")
        segments = []
    for segment in segments:
        if not isinstance(segment, Mapping):
            blockers.append("invalid_segment_record")
            continue
        start, end = segment.get("start"), segment.get("end")
        if (type(start) is not int or type(end) is not int or start < 0
                or end <= start or end > len(text)):
            blockers.append("segment_offset_out_of_bounds")
        elif text[start:end] != segment.get("text"):
            blockers.append("segment_text_mismatch")
    return {"status": "verified_body_snapshot" if not blockers else "blocked",
            "blockers": list(dict.fromkeys(blockers))}


def manifest_from_existing_text_material(
    material: Any, *, source_metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Re-hash a saved full visible-body snapshot without claiming raw HTML.

    Earlier acceptance reports retained the complete visible body but not the
    raw HTTP response hash. This manifest verifies the saved text and offsets,
    while marking raw response provenance and currentness as unavailable.
    """
    if not isinstance(material, Mapping) or not isinstance(material.get("source_ref"), Mapping):
        raise ValueError("saved source material is missing its source reference")
    source = material["source_ref"]
    required = (source.get("source_id"), source.get("url"), source.get("title"), source.get("checked_at"))
    if any(not isinstance(value, str) or not value.strip() for value in required):
        raise ValueError("saved source material lacks source identity, URL, title, or fetch time")
    if material.get("read_status") != "full" or not isinstance(material.get("text"), str):
        raise ValueError("saved source material is not marked as a full body")
    text = material["text"]
    if not text.strip():
        raise ValueError("saved source body is empty")
    counts: dict[str, int] = defaultdict(int)
    segments = []
    offset = 0
    for line in text.splitlines(keepends=True):
        segment_text = line.rstrip("\r\n")
        start, end = offset, offset + len(segment_text)
        offset += len(line)
        if not segment_text.strip():
            continue
        digest = sha256(segment_text.encode("utf-8")).hexdigest()
        occurrence = counts[digest]
        counts[digest] += 1
        segments.append({
            "segment_id": "seg-" + sha256(
                f"{source['source_id']}\0{digest}\0{occurrence}".encode("utf-8")
            ).hexdigest()[:24],
            "occurrence": occurrence, "start": start, "end": end, "text": segment_text,
        })
    if not segments:
        raise ValueError("saved source body has no addressable text segments")
    return {
        "source_id": source["source_id"], "source_title": source["title"],
        "requested_url": source["url"], "final_url": source["url"],
        "fetched_at": source["checked_at"], "read_status": "full",
        "snapshot_origin": "existing_visible_body_text", "current_page_rechecked": False,
        "raw_content_sha256": None, "raw_body_available": False,
        "body_text_sha256": sha256(text.encode("utf-8")).hexdigest(),
        "body_characters": len(text), "segment_method": "saved-text-lines-v1",
        "segments": segments, "source_metadata": dict(source_metadata or {}),
    }


def load_existing_source_bundle(
    folder: str | Path, *, expected_sources: Mapping[str, str],
) -> dict[str, Any]:
    """Load and locally verify an existing full-text bundle without network access."""
    folder = Path(folder)
    material_path, metadata_path = folder / "materials.json", folder / "sources.json"
    materials = json.loads(material_path.read_text(encoding="utf-8"))
    metadata = json.loads(metadata_path.read_text(encoding="utf-8")) if metadata_path.exists() else []
    if not isinstance(materials, list) or not isinstance(metadata, list):
        raise ValueError("saved source bundle must contain material and metadata lists")
    metadata_by_id = {row.get("source_id"): row for row in metadata if isinstance(row, Mapping)}
    by_id: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    for material in materials:
        if isinstance(material, Mapping) and isinstance(material.get("source_ref"), Mapping):
            by_id[str(material["source_ref"].get("source_id"))].append(material)
    if set(by_id) != set(expected_sources):
        raise ValueError("saved source bundle does not contain exactly the expected source IDs")
    normalized_materials, normalized_sources, manifests = [], [], []
    for source_id, expected_url in expected_sources.items():
        rows = by_id[source_id]
        if len(rows) != 1:
            raise ValueError("saved source bundle contains duplicate source identities")
        saved_material = dict(rows[0])
        source_ref = dict(saved_material.get("source_ref", {}))
        if source_ref.get("url") != expected_url:
            raise ValueError("saved source URL is outside the fixed allowlist")
        meta = metadata_by_id.get(source_id, {})
        if (meta.get("source_id") != source_id or meta.get("url") != expected_url
                or meta.get("title") != source_ref.get("title")):
            raise ValueError("saved acquisition metadata does not match the fixed source identity")
        raw_path = folder / (source_id + ".html")
        if not raw_path.is_file() or meta.get("snapshot_complete") is not True:
            raise ValueError("saved raw HTML or completed acquisition metadata is missing")
        raw_body = raw_path.read_bytes()
        raw_hash = sha256(raw_body).hexdigest()
        if not isinstance(meta.get("sha256"), str) or raw_hash != meta["sha256"]:
            raise ValueError("saved raw HTML does not match its recorded acquisition hash")
        material, manifest = extract_body_snapshot(
            source_id=source_id, source_title=source_ref["title"],
            requested_url=expected_url, final_url=expected_url,
            fetched_at=source_ref["checked_at"], raw_body=raw_body,
            content_type=meta.get("content_type", "unknown_saved_html_content_type"),
        )
        material["source_ref"]["verification_status"] = source_ref.get("verification_status", "reachable")
        manifest.update(snapshot_origin="existing_raw_html", current_page_rechecked=False,
                        final_url_verified=False,
                        historical_final_url_status="not_recorded_in_original_acceptance")
        manifest["source_metadata"] = dict(meta)
        check = verify_material_snapshot(material, manifest)
        if check["blockers"] != ["historical_final_url_not_recorded"]:
            raise ValueError("saved source body failed hash/segment validation: " + ",".join(check["blockers"]))
        normalized_materials.append(material)
        manifests.append(manifest)
        normalized_sources.append({
            "source_id": source_id, "url": expected_url, "final_url": expected_url,
            "title": source_ref["title"], "fetched_at": source_ref["checked_at"],
            "license_note": meta.get("license_note"),
            "read_status": "full", "snapshot_complete": True,
            "snapshot_origin": "existing_raw_html", "current_page_rechecked": False,
            "raw_content_sha256": raw_hash, "body_text_sha256": manifest["body_text_sha256"],
            "characters": manifest["body_characters"], "segments": len(manifest["segments"]),
            "historical_final_url_status": "not_recorded_in_original_acceptance",
            "previous_metadata": dict(meta),
        })
    conflicts = detect_material_conflicts(normalized_materials)
    if conflicts:
        raise ValueError("saved source bundle contains conflicting source bodies")
    return {
        "materials": normalized_materials,
        "sources": normalized_sources,
        "body_evidence": {
            "source_snapshots": manifests, "claim_locators": [],
            "bundle_origin": "existing_local_snapshot", "bundle_directory": str(folder.resolve()),
            "bundle_materials_sha256": sha256(material_path.read_bytes()).hexdigest(),
            "bundle_metadata_sha256": sha256(metadata_path.read_bytes()).hexdigest() if metadata_path.exists() else None,
            "current_page_rechecked": False, "raw_source_response_hashes_available": True,
            "historical_final_urls_recorded": False,
            "source_origin_review_required": True,
            "semantic_support_certified": False,
        },
    }


def detect_material_conflicts(materials: Any) -> list[dict[str, Any]]:
    """Report duplicate source IDs whose supplied references/body disagree."""
    by_id: dict[str, list[Mapping[str, Any]]] = defaultdict(list)
    if not isinstance(materials, list):
        return [{"source_id": None, "reason": "materials_not_a_list"}]
    for item in materials:
        if not isinstance(item, Mapping) or not isinstance(item.get("source_ref"), Mapping):
            continue
        source_id = item["source_ref"].get("source_id")
        if isinstance(source_id, str):
            by_id[source_id].append(item)
    conflicts = []
    for source_id, rows in by_id.items():
        if len(rows) < 2:
            continue
        fingerprints = set()
        for row in rows:
            canonical = json.dumps({"source_ref": row.get("source_ref"), "text": row.get("text"),
                                    "read_status": row.get("read_status")},
                                   ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            fingerprints.add(sha256(canonical.encode("utf-8")).hexdigest())
        if len(fingerprints) > 1:
            conflicts.append({"source_id": source_id, "reason": "conflicting_materials"})
    return conflicts


def build_claim_segment_locators(
    review_package: Mapping[str, Any], materials: list[Mapping[str, Any]],
    manifests: list[Mapping[str, Any]], candidate: Mapping[str, Any], *, limit_per_source: int = 3,
) -> dict[str, Any]:
    """Find navigational body segments for human review; never decide support."""
    if limit_per_source < 1:
        raise ValueError("limit_per_source must be positive")
    conflicts = detect_material_conflicts(list(materials))
    material_by_id = {item.get("source_ref", {}).get("source_id"): item for item in materials
                      if isinstance(item, Mapping) and isinstance(item.get("source_ref"), Mapping)}
    manifest_by_id = {item.get("source_id"): item for item in manifests if isinstance(item, Mapping)}
    node_by_id = {item["value"].get("node_id"): item for item in candidate.get("operations", [])
                  if isinstance(item, Mapping) and item.get("op") in {"add_node", "update_node"}
                  and isinstance(item.get("value"), Mapping)}
    # Include endpoint labels when locating relation claims; IDs alone do not
    # provide useful body search terms.
    graph_nodes = {item.get("node_id"): item for item in candidate.get("nodes", [])
                   if isinstance(item, Mapping)}
    graph_nodes.update({node_id: row["value"] for node_id, row in node_by_id.items()})
    output = []
    for claim in review_package.get("claims", []):
        if not isinstance(claim, Mapping):
            continue
        refs = claim.get("source_refs") if isinstance(claim.get("source_refs"), list) else []
        content = claim.get("content", {})
        search_text = json.dumps(content, ensure_ascii=False, sort_keys=True)
        if claim.get("claim_type") in {"graph_relation", "all_any_prerequisite_group"}:
            relation_json = json.dumps(content, ensure_ascii=False, sort_keys=True)
            for node_id, node in graph_nodes.items():
                if str(node_id) in relation_json:
                    search_text += " " + json.dumps(node, ensure_ascii=False, sort_keys=True)
        locators = []
        blockers = []
        if not refs:
            blockers.append("claim_has_no_candidate_source_refs")
        for source_id in refs:
            material = material_by_id.get(source_id)
            manifest = manifest_by_id.get(source_id)
            check = verify_material_snapshot(material, manifest)
            non_navigable_blockers = [reason for reason in check["blockers"]
                                      if reason != "historical_final_url_not_recorded"]
            if non_navigable_blockers:
                blockers.extend(f"{source_id}:{reason}" for reason in check["blockers"])
                continue
            blockers.extend(f"{source_id}:{reason}" for reason in check["blockers"])
            tokens = _tokens(search_text)
            ranked = []
            for segment in manifest["segments"]:
                overlap = tokens & _tokens(segment["text"])
                if overlap:
                    ranked.append((len(overlap), segment["start"], segment, sorted(overlap)[:20]))
            ranked.sort(key=lambda row: (-row[0], row[1], row[2]["segment_id"]))
            if not ranked:
                blockers.append(f"{source_id}:no_corresponding_body_segment")
            for score, _start, segment, matched_terms in ranked[:limit_per_source]:
                locators.append({"source_id": source_id, "segment_id": segment["segment_id"],
                    "start": segment["start"], "end": segment["end"], "quote": segment["text"],
                    "retrieval_score": score, "matched_terms": matched_terms,
                    "locator_only": True,
                    "source_url_confirmation_required": "historical_final_url_not_recorded" in check["blockers"],
                    "review_status": "pending_human_confirmation"})
        output.append({"claim_id": claim.get("claim_id"), "claim_type": claim.get("claim_type"),
            "content": content, "source_refs": refs, "locator_candidates": locators,
            "blocking_reasons": list(dict.fromkeys(blockers)), "semantic_decision": "pending",
            "note": "片段排序只用于导航，不证明正文支持该主张。"})
    origin_pending = any(item.get("final_url_verified") is False for item in manifests)
    status = "blocked_material_conflict" if conflicts else (
        "ready_with_source_origin_pending" if origin_pending else "ready_for_human_navigation")
    return {"status": status,
            "conflicts": conflicts, "claims": output,
            "semantic_decisions_created": 0, "material_support_certified": False}


def validate_body_locator(material: Any, manifest: Any, locator: Any) -> dict[str, Any]:
    """Validate a reviewer-facing locator against the exact saved body text."""
    snapshot = verify_material_snapshot(material, manifest)
    if snapshot["status"] != "verified_body_snapshot":
        return {"status": "blocked", "blockers": snapshot["blockers"]}
    if not isinstance(locator, Mapping):
        return {"status": "blocked", "blockers": ["invalid_locator"]}
    source_id = material["source_ref"]["source_id"]
    if locator.get("source_id") != source_id:
        return {"status": "blocked", "blockers": ["citation_source_outside_material"]}
    start, end = locator.get("start"), locator.get("end")
    text = material["text"]
    if type(start) is not int or type(end) is not int or start < 0 or end <= start or end > len(text):
        return {"status": "blocked", "blockers": ["citation_offset_out_of_bounds"]}
    if "quote" in locator and locator["quote"] != text[start:end]:
        return {"status": "blocked", "blockers": ["citation_quote_mismatch"]}
    segment_ids = {segment["segment_id"] for segment in manifest["segments"]
                   if segment["start"] == start and segment["end"] == end}
    if locator.get("segment_id") not in segment_ids:
        return {"status": "blocked", "blockers": ["citation_segment_mismatch"]}
    return {"status": "bound_to_exact_body", "blockers": [],
            "semantic_support": "not_assessed"}


def _tokens(value: str) -> set[str]:
    tokens = {match.casefold() for match in _WORD.findall(value) if match.casefold() not in _STOP}
    for sequence in _CJK.findall(value):
        if len(sequence) == 1:
            tokens.add(sequence)
        else:
            tokens.update(sequence[index:index + 2] for index in range(len(sequence) - 1))
    return tokens
