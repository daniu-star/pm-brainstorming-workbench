"""contracts 子模块：命令载荷（澄清/简报/证据/脑暴/决策/审计/控制）（自原 contracts.py 按行切片，勿手改结构）。"""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from datetime import datetime, timezone
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# 依赖的前序子模块（按依赖顺序再导出）
from .constants import *  # noqa: F401,F403
from .enums import *  # noqa: F401,F403
from .models_product import *  # noqa: F401,F403

# ---- 原 contracts.py 第 1135-1164 行 ----
class ClarifyPayload(StrictModel):
    content: str = Field(min_length=1, max_length=MAX_USER_INPUT_CHARS)


class ConfirmBriefPayload(StrictModel):
    expected_product_version: int = Field(ge=1)
    fields: dict[str, str] = Field(default_factory=dict)


class SkipClarificationPayload(StrictModel):
    reason: str | None = Field(default=None, max_length=500)


class BriefFieldUpdate(StrictModel):
    value: str | None = None
    status: BriefFieldStatus = BriefFieldStatus.proposed


class ReviseBriefPayload(StrictModel):
    expected_product_version: int = Field(ge=1)
    fields: dict[str, BriefFieldUpdate] = Field(min_length=1)
    note: str | None = Field(default=None, max_length=2000)

    @field_validator("fields")
    @classmethod
    def _known_fields(cls, value: dict[str, BriefFieldUpdate]) -> dict[str, BriefFieldUpdate]:
        unknown = [k for k in value if k not in BRIEF_FIELDS]
        if unknown:
            raise ValueError(f"unknown brief fields: {unknown}")
        return value

# ---- 原 contracts.py 第 1286-1344 行 ----
class AddEvidencePayload(StrictModel):
    kind: EvidenceKind
    title: str = Field(default="", max_length=300)
    excerpt: str = Field(min_length=1, max_length=MAX_EVIDENCE_EXCERPT_CHARS)
    source_uri: str | None = Field(default=None, max_length=1000)
    source_date: str | None = Field(default=None, max_length=64)
    limitations: str | None = Field(default=None, max_length=1000)


class BrainstormPayload(StrictModel):
    content: str = Field(min_length=1, max_length=MAX_USER_INPUT_CHARS)
    target: TargetRole = TargetRole.auto


class ConfirmDecisionPayload(StrictModel):
    expected_product_version: int = Field(ge=1)
    decision_id: str = Field(min_length=1, max_length=64)
    option_id: str | None = Field(default=None, max_length=64)
    rationale: str | None = Field(default=None, max_length=2000)


class StartAuditPayload(StrictModel):
    expected_product_version: int | None = Field(default=None, ge=1)


class AnswerAuditPayload(StrictModel):
    audit_id: str = Field(min_length=1, max_length=64)
    question_id: str = Field(min_length=1, max_length=64)
    answer: str = Field(min_length=1, max_length=MAX_USER_INPUT_CHARS)


class CorrectAssessmentPayload(StrictModel):
    audit_id: str = Field(min_length=1, max_length=64)
    expected_audit_version: int = Field(ge=1)
    dimension: str | None = None
    question_id: str | None = Field(default=None, max_length=64)
    assessment: Assessment
    rationale: str = Field(min_length=1, max_length=2000)
    evidence_refs: list[str] = Field(default_factory=list, max_length=MAX_REFS_PER_ITEM)

    @model_validator(mode="after")
    def _target_present(self) -> "CorrectAssessmentPayload":
        if not self.dimension and not self.question_id:
            raise ValueError("dimension 或 question_id 至少提供一个")
        if self.dimension and self.dimension not in AUDIT_DIMENSIONS:
            raise ValueError(f"unknown dimension: {self.dimension}")
        return self


class RebuildLegacyPayload(StrictModel):
    expected_product_version: int | None = Field(default=None, ge=1)


class EndAuditPayload(StrictModel):
    audit_id: str = Field(min_length=1, max_length=64)


class CancelAuditPayload(StrictModel):
    audit_id: str = Field(min_length=1, max_length=64)
