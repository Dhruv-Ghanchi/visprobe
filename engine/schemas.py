"""Pydantic data contracts (TaskSpec, AuditResult). Locked first - everything else serialises through these."""
from __future__ import annotations
from typing import Any, Dict, List, Literal, Optional
from pydantic import BaseModel, Field

Domain = Literal["chart", "document", "spatial"]
Difficulty = Literal["easy", "medium", "hard"]
AnswerType = Literal["numeric", "choice", "boolean", "exact_string"]
FAILURE_CATEGORIES = ["NONE", "PERCEPTION_ERROR", "REASONING_ERROR", "COMPOUND_ERROR", "FORMAT_ERROR", "HALLUCINATION"]


class LayerRecord(BaseModel):
    passed: bool = True
    metrics: Dict[str, Any] = Field(default_factory=dict)


class Violation(BaseModel):
    code: str
    detail: str = ""
    bboxes: List[List[float]] = Field(default_factory=list)


class AuditResult(BaseModel):
    passed: bool
    attempts_needed: int = 1
    layer1_geometry: Dict[str, Any]
    layer2_readability: Dict[str, Any]
    layer3_visibility: Dict[str, Any]
    rejection_reason: Optional[str] = None
    failed_layer: Optional[int] = None
    violations: List[Violation] = Field(default_factory=list)


class TargetEntity(BaseModel):
    id: str
    label: str
    value: Any = None
    bbox: Optional[List[float]] = None


class Evidence(BaseModel):
    target_entities: List[TargetEntity] = Field(default_factory=list)
    perception_prompt: str = ""
    perception_values: Dict[str, Any] = Field(default_factory=dict)
    reasoning_prompt: str = ""


class TaskSpec(BaseModel):
    task_id: str
    dataset_id: str
    seed: int
    domain: Domain
    difficulty: Difficulty
    task_type: str
    is_counterfactual: bool = False
    counterfactual_pair_id: Optional[str] = None
    counterfactual_role: Optional[Literal["A", "B"]] = None
    mutation: Optional[str] = None
    is_unanswerable: bool = False
    scene_graph: Dict[str, Any]
    question: str
    answer_type: AnswerType
    ground_truth: str
    tolerance: float = 0.0
    options: Optional[List[str]] = None
    ground_truth_evidence: Evidence
    image_path: str
    image_sha256: str
    audit_record: AuditResult
