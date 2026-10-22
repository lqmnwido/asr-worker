"""Validate source links, not the truth or semantic entailment of LLM claims."""

from transcript_acceptance import analysis_segments


def evidence_input(segments):
    return [dict(segmentId=s.get("segmentId"), start=s.get("startSeconds", s.get("start")),
                 end=s.get("endSeconds", s.get("end")), speaker=s.get("speaker", "Unknown"),
                 text=s.get("text", ""),
                 reviewRequired=s.get("asr_quality", {}).get("review_required", False))
            for s in analysis_segments(segments)]


def validate_claims(claims, segments):
    sources = {s["segmentId"]: s for s in evidence_input(segments) if s["segmentId"]}
    accepted, rejected = [], 0
    if not isinstance(claims, list):
        return [], 1
    for claim in claims:
        if not isinstance(claim, dict):
            rejected += 1
            continue
        text, source_id, quote = claim.get("text"), claim.get("sourceSegmentId"), claim.get("quote")
        source = sources.get(source_id) if isinstance(source_id, str) else None
        if not isinstance(text, str) or not text.strip() or not source or not isinstance(quote, str) \
                or not quote.strip() or quote not in source["text"]:
            rejected += 1
            continue
        accepted.append(dict(
            kind=claim.get("kind") if claim.get("kind") in ("decision", "action", "deadline", "fact") else "fact",
            text=text, sourceSegmentId=source_id, quote=quote,
            start=source["start"], end=source["end"], speaker=source["speaker"],
            sourceReviewRequired=source["reviewRequired"],
            status="draft_needs_audio_review",
        ))
    return accepted, rejected
