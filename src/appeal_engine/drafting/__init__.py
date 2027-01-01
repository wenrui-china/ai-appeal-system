"""定责报告与转办报告初稿生成引擎（严格对齐 /design-principles 与 /project-goals）。"""

from .report_generator import (
    MISSING_UNVERIFIED_PLACEHOLDER,
    DraftReviewStatus,
    DraftValidationResult,
    EvidenceCitation,
    EvidenceMissingCategory,
    FourWaySeparation,
    MissingEvidenceItem,
    ReportDraftBundle,
    ReportDraftType,
    ThreeStageResolution,
    compute_edit_diff_ratio,
    export_draft_to_docx_bytes,
    generate_report_draft,
    validate_report_draft,
)

__all__ = [
    "MISSING_UNVERIFIED_PLACEHOLDER",
    "DraftReviewStatus",
    "DraftValidationResult",
    "EvidenceCitation",
    "EvidenceMissingCategory",
    "FourWaySeparation",
    "MissingEvidenceItem",
    "ReportDraftBundle",
    "ReportDraftType",
    "ThreeStageResolution",
    "compute_edit_diff_ratio",
    "export_draft_to_docx_bytes",
    "generate_report_draft",
    "validate_report_draft",
]
