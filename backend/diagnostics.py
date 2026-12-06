"""2-Stage Perception-vs-Reasoning diagnostic probe.

Stage 1 (perception, WITH image): extract only the raw visual evidence listed in ground_truth_evidence.
Stage 2 (reasoning, TEXT ONLY): give the ground-truth evidence values and ask for the final answer.
Attribution (mutually exclusive):
  unparseable main answer          -> FORMAT_ERROR
  S1 fail, S2 pass                 -> PERCEPTION_ERROR
  S1 pass, S2 fail                 -> REASONING_ERROR
  S1 fail, S2 fail                 -> COMPOUND_ERROR
  S1 pass, S2 pass (but e2e wrong) -> REASONING_ERROR (model cannot chain correct parts = integration/reasoning)
  unanswerable task answered       -> HALLUCINATION (no probe needed: evidence is absent by construction)
"""
from __future__ import annotations
from typing import Optional
from .grader import extract_answer, grade, grade_perception


def attribute_failure(parse_ok: bool, stage1_correct: Optional[bool], stage2_correct: Optional[bool]) -> str:
    if not parse_ok:
        return "FORMAT_ERROR"
    if stage1_correct is None or stage2_correct is None:
        return "UNDIAGNOSED"
    if not stage1_correct and stage2_correct:
        return "PERCEPTION_ERROR"
    if stage1_correct and not stage2_correct:
        return "REASONING_ERROR"
    if not stage1_correct and not stage2_correct:
        return "COMPOUND_ERROR"
    return "REASONING_ERROR"


def run_probe(client, model: str, spec: dict, image_bytes: bytes) -> dict:
    ev = spec["ground_truth_evidence"]
    s1 = client.complete(model, ev["perception_prompt"], image_bytes=image_bytes, image_sha=spec["image_sha256"], task=spec, kind="perception")
    s1_ok = grade_perception(s1["text"], ev["perception_values"])
    s2 = client.complete(model, ev["reasoning_prompt"] + "\nGive the final answer inside <answer>...</answer> tags.",
                         task=spec, kind="reasoning")
    s2_ok = grade(extract_answer(s2["text"]), spec)
    return dict(stage1_response=s1["text"], stage1_correct=s1_ok, stage2_response=s2["text"], stage2_correct=s2_ok,
                latency_ms=s1["latency_ms"] + s2["latency_ms"], tokens=s1["tokens"] + s2["tokens"])
