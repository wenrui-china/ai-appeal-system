#!/usr/bin/env python3
"""
基于 L1 全国通用底座生成江西(JX)/贵州(GZ)专属编译规则包（不触动山东 SD 既定快照）。
严格遵守 /design-principles 原则#2（各省规则独立隔离，江西启用 12 条南昌定制规则，贵州采用保守试点底座）。
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent


def _compute_sha256(obj: Any) -> str:
    canonical = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def build_derived_province_package(
    province_code: str,
    version: str,
    province_label: str,
    stage_label: str,
    policy_switches: dict[str, bool],
) -> Path:
    sd_path = ROOT / "rules" / "provinces" / "sd" / "v3.0.0-sd" / "compiled_effective_package.json"
    base = json.loads(sd_path.read_text(encoding="utf-8"))

    enable_nanchang = bool(policy_switches.get("enable_nanchang_custom_audit_rules", False))
    audit_rules = []
    enabled_cnt = 0
    for rule in base["audit_rules"]:
        r = dict(rule)
        if r.get("layer_scope") == "L2_PROVINCE_CUSTOM":
            r["enabled"] = enable_nanchang
        else:
            r["enabled"] = True
        if r["enabled"]:
            enabled_cnt += 1
        audit_rules.append(r)

    body: dict[str, Any] = {
        k: v
        for k, v in base.items()
        if k not in ("checksum_sha256", "audit_rules", "policy_switches", "stats")
    }
    body["package_id"] = f"pkg-{province_code.lower()}-{version}"
    body["province_code"] = province_code.upper()
    body["province_label"] = province_label
    body["deployment_stage"] = stage_label
    body["version"] = version
    body["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    body["policy_switches"] = dict(policy_switches)
    body["audit_rules"] = audit_rules
    stats = dict(base.get("stats", {}))
    stats["audit_rules_enabled"] = enabled_cnt
    stats["nanchang_custom_enabled"] = enable_nanchang
    body["stats"] = stats

    checksum = _compute_sha256(body)
    body["checksum_sha256"] = checksum

    out_dir = ROOT / "rules" / "provinces" / province_code.lower() / version
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "compiled_effective_package.json"
    out_path.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        f"[OK] Built {province_code} ({version}): enabled_audit_rules={enabled_cnt}/200 | "
        f"nanchang_custom={enable_nanchang} | sha256={checksum[:16]}…"
    )
    return out_path


def main() -> None:
    # 江西移动（已商用）：启用 12 条南昌定制稽核规则，关闭山东专属推断口径开关
    build_derived_province_package(
        province_code="JX",
        version="v3.0.0-jx",
        province_label="江西移动",
        stage_label="PRODUCTION",
        policy_switches={
            "policy_04_sms_require_contract_and_penalty_inferred": False,
            "policy_12_broad_2_1_6_extension_inferred": False,
            "policy_27_compound_clause_decompose_inferred": False,
            "policy_39_downgrade_4_2_1_with_substantive_liable": True,
            "policy_40_four_step_missing_evidence": True,
            "enable_nanchang_custom_audit_rules": True,
        },
    )
    # 贵州移动（试点阶段）：保守 L1 全国通用底座，关闭南昌定制与山东推断开关
    build_derived_province_package(
        province_code="GZ",
        version="v3.0.0-gz",
        province_label="贵州移动",
        stage_label="PILOT",
        policy_switches={
            "policy_04_sms_require_contract_and_penalty_inferred": False,
            "policy_12_broad_2_1_6_extension_inferred": False,
            "policy_27_compound_clause_decompose_inferred": False,
            "policy_39_downgrade_4_2_1_with_substantive_liable": True,
            "policy_40_four_step_missing_evidence": True,
            "enable_nanchang_custom_audit_rules": False,
        },
    )


if __name__ == "__main__":
    main()
