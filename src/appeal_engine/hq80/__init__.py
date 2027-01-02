"""总部 80 践诺渠道 5 日独立闭环引擎（与工信部 MIIT 六要素/无效举证完全隔离）。"""

from .pledge_engine import (
    HQ80_DEADLINE_DAYS,
    HQ80_UNVERIFIED_PLACEHOLDER,
    HQ80CheckItem,
    HQ80FeedbackBundle,
    HQ80OriginType,
    HQ80ReviewStatus,
    HQ80SlaStatus,
    evaluate_and_draft_hq80,
)

__all__ = [
    "HQ80_DEADLINE_DAYS",
    "HQ80_UNVERIFIED_PLACEHOLDER",
    "HQ80CheckItem",
    "HQ80FeedbackBundle",
    "HQ80OriginType",
    "HQ80ReviewStatus",
    "HQ80SlaStatus",
    "evaluate_and_draft_hq80",
]
