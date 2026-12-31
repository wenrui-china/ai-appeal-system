"""核心领域数据模型（与 PostgreSQL DDL 及 JSON Schema 强对齐）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from enum import Enum
from typing import Any


class AuditMode(str, Enum):
    MIIT_EXTERNAL = "MIIT_EXTERNAL"
    PROV_SELF_CHECK = "PROV_SELF_CHECK"


class EvidenceStatus(str, Enum):
    RECOGNIZED = "RECOGNIZED"
    RECOG_FAILED = "RECOG_FAILED"
    NOT_EXIST = "NOT_EXIST"


class TypographyConclusion(str, Enum):
    PROMINENT = "PROMINENT"
    NOT_PROMINENT = "NOT_PROMINENT"
    INDETERMINABLE = "INDETERMINABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class SignatureState(str, Enum):
    CLEAR_HANDWRITING = "clear_handwriting"
    MASKED = "masked"
    OCCLUDED = "occluded"
    CROPPED = "cropped"
    NO_AREA = "no_area"
    FAILED = "failed"
    NOT_APPLICABLE = "NOT_APPLICABLE"


class Verdict(str, Enum):
    LIABLE = "LIABLE"
    RISK_PENDING = "RISK_PENDING"
    NOT_LIABLE = "NOT_LIABLE"
    NOT_APPLICABLE = "NOT_APPLICABLE"
    EXEMPTED = "EXEMPTED"
    OBSERVE_ONLY = "OBSERVE_ONLY"


class ReportBucket(str, Enum):
    LIABLE_LIST = "LIABLE_LIST"
    RISK_LIST = "RISK_LIST"
    OBSERVE_POOL = "OBSERVE_POOL"
    PROCESS_LOG = "PROCESS_LOG"


class DisputeBranch(str, Enum):
    FEE = "FEE"
    NOTICE = "NOTICE"
    PROCESS = "PROCESS"
    EVIDENCE = "EVIDENCE"
    SERVICE = "SERVICE"
    IDENTITY = "IDENTITY"


class DisputeGranularity(str, Enum):
    ALL = "ALL"
    SPECIFIC_BUSINESS = "SPECIFIC_BUSINESS"
    SPECIFIC_MONTH = "SPECIFIC_MONTH"
    SPECIFIC_AMOUNT = "SPECIFIC_AMOUNT"


class EnterpriseReplyType(str, Enum):
    FULL_DENIAL = "FULL_DENIAL"
    PARTIAL_CONFIRM = "PARTIAL_CONFIRM"
    EVIDENCE_PROVIDED = "EVIDENCE_PROVIDED"


class ExternalVerifyStatus(str, Enum):
    HIT_MATCH = "HIT_MATCH"
    HIT_MISMATCH = "HIT_MISMATCH"
    NOT_FOUND = "NOT_FOUND"
    ADAPTER_UNAVAILABLE = "ADAPTER_UNAVAILABLE"
    TIMEOUT = "TIMEOUT"


MIN_VERIFIED_ASR_CONFIDENCE = 0.75


@dataclass
class EvidenceLocator:
    """红线#4：每条结论必须可追溯到附件页码、截图坐标或录音起止时间点；听不清禁作已核实原话。"""

    file_id: str
    logical_index: int = 0
    page_no: int | None = None
    bbox: tuple[float, float, float, float] | None = None
    audio_start_ms: int | None = None
    audio_end_ms: int | None = None
    speaker_role: str = ""  # AGENT | CUSTOMER | UNKNOWN
    asr_confidence: float | None = None
    quote: str = ""

    @property
    def is_verified_verbatim(self) -> bool:
        """听不清（ASR 置信度低于阈值）的转写严禁当作已核实原话。"""
        if self.asr_confidence is not None and self.asr_confidence < MIN_VERIFIED_ASR_CONFIDENCE:
            return False
        return True


@dataclass
class EvidenceArtifact:
    artifact_id: str
    logical_index: int
    declared_name: str
    status: EvidenceStatus
    content_types: list[str]
    full_verbatim_text: str = ""
    typography: TypographyConclusion = TypographyConclusion.NOT_APPLICABLE
    has_typography_section: bool = False
    signature_state: SignatureState = SignatureState.NOT_APPLICABLE
    recognition_mode: str = "MODE_A_PIPELINE"
    model_name: str = "unknown"
    version: int = 1
    extracted_elements: dict[str, Any] = field(default_factory=dict)
    has_defect: bool = False
    evidence_locators: list[EvidenceLocator] = field(default_factory=list)


@dataclass
class ExternalVerifyResult:
    adapter_type: str
    status: ExternalVerifyStatus
    platform_name: str = ""
    detail: str = ""
    manual_fallback_guide: str = ""


@dataclass
class AppealCaseContext:
    case_id: str
    province_code: str = "SD"
    source_channel: str = "MIIT"
    audit_mode: AuditMode = AuditMode.MIIT_EXTERNAL
    category_l3: str = ""
    business_handle_date: date | None = None
    appeal_submitted_date: date | None = None
    contract_expire_date: date | None = None
    deactivation_date: date | None = None
    suspend_date: date | None = None
    dispute_branches: list[DisputeBranch] = field(default_factory=list)
    dispute_granularity: DisputeGranularity = DisputeGranularity.ALL
    enterprise_reply_type: EnterpriseReplyType = EnterpriseReplyType.FULL_DENIAL
    dispute_type_tags: set[str] = field(default_factory=set)
    artifacts: list[EvidenceArtifact] = field(default_factory=list)
    external_verifications: dict[str, ExternalVerifyResult] = field(default_factory=dict)
    reinspection_loop: int = 0
    max_reinspection_loops: int = 2


@dataclass
class TargetedReinspectionDirective:
    clause_code: str
    target_artifact_id: str
    missing_elements: list[str]
    focus_question: str
    loop_index: int


@dataclass
class LiabilityAssessment:
    clause_code: str
    clause_text: str
    recall_channels: list[str]
    verdict: Verdict
    report_bucket: ReportBucket
    trigger_facts: str
    current_gap: str = ""
    external_query_path: str = ""
    exemption_applied: str = ""
    policies_applied: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)
    evidence_locators: list[EvidenceLocator] = field(default_factory=list)
    reinspection_directive: TargetedReinspectionDirective | None = None


@dataclass
class ObserveItem:
    item: str
    weak_clue: str
    reason_not_in_risk: str
    linked_clause_code: str | None = None


@dataclass
class LiabilityReport:
    case_id: str
    rev_no: int
    rule_package_version: str
    audit_mode: AuditMode
    liable_list: list[LiabilityAssessment] = field(default_factory=list)
    risk_list: list[LiabilityAssessment] = field(default_factory=list)
    observe_pool: list[ObserveItem] = field(default_factory=list)
    process_log: list[LiabilityAssessment] = field(default_factory=list)
    overall_summary_line: str = ""
    reinspection_directives: list[TargetedReinspectionDirective] = field(default_factory=list)


@dataclass
class AuditCheckResult:
    rule_id: str
    result: str  # PASS | FAIL | NOT_CHECKED | NOT_APPLICABLE
    summary: str
    evidence_refs: list[str] = field(default_factory=list)
    fix_suggestion: str = ""
