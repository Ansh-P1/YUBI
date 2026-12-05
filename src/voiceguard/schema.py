"""Input and output models. Input is lenient: unknown fields are ignored."""

from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .taxonomy import Verdict, ViolationType


class Turn(BaseModel):
    model_config = ConfigDict(extra="ignore")

    speaker: str
    text: str
    t_start: Optional[float] = None
    t_end: Optional[float] = None

    @field_validator("speaker")
    @classmethod
    def _known_speaker(cls, value: str) -> str:
        speaker = value.strip().lower()
        if speaker not in ("agent", "customer"):
            raise ValueError("speaker must be 'agent' or 'customer'")
        return speaker


class Label(BaseModel):
    model_config = ConfigDict(extra="ignore")

    type: str
    turn_idx: int = 0
    severity: str = "high"


class Call(BaseModel):
    model_config = ConfigDict(extra="ignore")

    call_id: str = Field(min_length=1, max_length=200)
    product: Optional[str] = None
    language: Optional[str] = None
    turns: list[Turn]
    labels: Optional[list[Label]] = None
    split: Optional[str] = None  # evaluation bookkeeping only; never read by detectors

    @field_validator("labels", mode="before")
    @classmethod
    def _drop_unusable_labels(cls, value):
        """Labels are optional scoring data. Bad ones must not stop a call being audited."""
        usable = isinstance(value, list) and all(
            isinstance(v, dict) and isinstance(v.get("type"), str)
            and isinstance(v.get("turn_idx", 0), int) for v in value)
        return value if usable or (isinstance(value, list) and not value) else None

    @field_validator("product", "language", "split", mode="before")
    @classmethod
    def _drop_non_text(cls, value):
        return value if isinstance(value, str) else None


class Violation(BaseModel):
    type: ViolationType
    severity: str
    turn_idx: int
    evidence: str
    detector: str
    confidence: float


class AuditResult(BaseModel):
    model_config = ConfigDict(protected_namespaces=())

    call_id: str
    verdict: Verdict
    violations: list[Violation] = []
    review_reasons: list[str] = []
    tiers_run: list[str] = []
    flags: list[str] = []
    latency_ms: float = 0.0
    pipeline_version: str = ""
    model_version: str = ""
