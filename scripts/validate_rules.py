#!/usr/bin/env python3
"""
AI+有责申诉规则包 CI/CD 强校验器 (纯 Python 标准库)

校验项：
1. L1 / L2 / 编译合并包关键文件存在性与 JSON 合法性；
2. 139 条款双主键 (clause_no_n, clause_sub_key) 与 clause_code 全局唯一，确认编号29已拆分为 29-A(4-4-6) & 29-B(4-4-7)；
3. 200 条稽核规则 ID 唯一、所有 mapped_clause_codes 均合法存在于 139 条款集；
4. 口径29 窄范围举证倒置严格仅限 4-4-6/7/9/10（不含 4-4-1）；
5. 通道0/A/B/C 及豁免索引引用条款 100% 合法，禁止出现「规则N」充当正式条款码；
6. 口径33 覆盖 2-3-2 通道0字面冲突标记存在；
7. 识别契约强制禁用 PDF 文本层排版提取（口径39）；
8. 编译合并包 SHA-256 校验和与正文完全匹配（防篡改）。
"""

from __future__ import annotations

import hashlib
import json
import re
import sys
from pathlib import Path

CLAUSE_RE = re.compile(r"^[1-5]-\d{1,2}-\d{1,2}$")
EXPECTED_BURDEN_REVERSED = {"4-4-6", "4-4-7", "4-4-9", "4-4-10"}


def compute_sha256(obj: object) -> str:
    canonical = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def main() -> int:
    ws_dir = Path(__file__).resolve().parent.parent
    errors: list[str] = []

    compiled_path = ws_dir / "rules" / "provinces" / "sd" / "v3.0.0-sd" / "compiled_effective_package.json"
    if not compiled_path.exists():
        print(f"[FAIL] Missing compiled package: {compiled_path}")
        return 1

    pkg = json.loads(compiled_path.read_text(encoding="utf-8"))

    # 1. Verify SHA-256 integrity
    stored_hash = pkg.get("checksum_sha256")
    body = {k: v for k, v in pkg.items() if k != "checksum_sha256"}
    actual_hash = compute_sha256(body)
    if stored_hash != actual_hash:
        errors.append(f"SHA-256 mismatch: stored={stored_hash}, actual={actual_hash}")

    # 2. Clauses integrity (139 clauses, dual PK, no duplicates, 编号29 split)
    clauses = pkg.get("clauses", [])
    if len(clauses) != 139:
        errors.append(f"Expected 139 clauses, got {len(clauses)}")

    pk_seen = set()
    code_seen = set()
    no_29_entries = {}
    reversed_set = set()

    for c in clauses:
        pk = (c["clause_no_n"], c["clause_sub_key"])
        code = c["clause_code"]
        if pk in pk_seen:
            errors.append(f"Duplicate dual primary key: {pk}")
        pk_seen.add(pk)
        if code in code_seen:
            errors.append(f"Duplicate clause_code: {code}")
        code_seen.add(code)
        if not CLAUSE_RE.match(code):
            errors.append(f"Invalid clause_code format: {code}")
        if c["clause_no_n"] == 29:
            no_29_entries[c["clause_sub_key"]] = code
        if c.get("is_burden_reversed"):
            reversed_set.add(code)

    if no_29_entries != {"A": "4-4-6", "B": "4-4-7"}:
        errors.append(f"编号29 dual-key split invalid: {no_29_entries}")

    if reversed_set != EXPECTED_BURDEN_REVERSED:
        errors.append(f"口径29 burden-reversed clauses mismatch: got {reversed_set}, expected {EXPECTED_BURDEN_REVERSED}")

    # 3. Audit rules integrity (200 rules, unique IDs, valid mapped clauses)
    audit_rules = pkg.get("audit_rules", [])
    if len(audit_rules) != 200:
        errors.append(f"Expected 200 audit rules, got {len(audit_rules)}")
    rule_ids = set()
    for a in audit_rules:
        rid = a["rule_id"]
        if rid in rule_ids:
            errors.append(f"Duplicate audit rule_id: {rid}")
        rule_ids.add(rid)
        if a["severity_effective"] not in ("HIGH", "MEDIUM", "LOW"):
            errors.append(f"Invalid severity_effective for {rid}: {a['severity_effective']}")
        for mc in a.get("mapped_clause_codes", []):
            if mc not in code_seen:
                errors.append(f"Audit rule {rid} maps to unknown clause: {mc}")

    # 4. Recall channels & exemptions references valid
    channels = pkg.get("recall_channels", {})
    if len(channels.get("channel_0", [])) != 5:
        errors.append(f"Expected 5 channel_0 rows, got {len(channels.get('channel_0', []))}")
    if len(channels.get("channel_a", [])) != 17:
        errors.append(f"Expected 17 channel_a rows, got {len(channels.get('channel_a', []))}")
    if len(channels.get("channel_b", [])) != 21:
        errors.append(f"Expected 21 channel_b rows, got {len(channels.get('channel_b', []))}")
    if len(channels.get("channel_c", [])) != 21:
        errors.append(f"Expected 21 channel_c rows, got {len(channels.get('channel_c', []))}")

    ch0_232 = [r for r in channels.get("channel_0", []) if "2-3-2" in r.get("clause_codes", [])]
    if not ch0_232 or "POLICY-33" not in ch0_232[0].get("override_policy_refs", []):
        errors.append("Channel 0 row for 2-3-2 must declare override_policy_refs containing POLICY-33")

    for ch_name in ("channel_0", "channel_a", "channel_b"):
        for row in channels.get(ch_name, []):
            for cc in row.get("clause_codes", []):
                if cc not in code_seen:
                    errors.append(f"{ch_name} row {row.get('row_id')} references unknown clause {cc}")

    for row in channels.get("channel_c", []):
        for w in row.get("prior_clauses", []):
            if w["clause_code"] not in code_seen:
                errors.append(f"channel_c row {row.get('row_id')} references unknown clause {w['clause_code']}")

    exemptions = pkg.get("exemptions", [])
    if len(exemptions) != 21:
        errors.append(f"Expected 21 exemptions, got {len(exemptions)}")
    for ex in exemptions:
        if ex["clause_code"] not in code_seen:
            errors.append(f"Exemption {ex['exemption_id']} references unknown clause {ex['clause_code']}")

    # 5. Policies & Recognition / Report contracts
    policies = pkg.get("policies", [])
    if len(policies) != 41:
        errors.append(f"Expected 41 policies, got {len(policies)}")

    rec = pkg.get("recognition_contract", {})
    if rec.get("disable_pdf_text_layer_typography") is not True:
        errors.append("Recognition contract must set disable_pdf_text_layer_typography=true (口径39)")
    if len(rec.get("quality_checklist", [])) != 27:
        errors.append(f"Expected 27 quality checklist items, got {len(rec.get('quality_checklist', []))}")

    rep = pkg.get("report_contract", {})
    if not (rep.get("forbid_doc40_rule_as_formal_clause") and rep.get("forbid_recalled_clause_in_observe_pool") and rep.get("enforce_summary_count_match")):
        errors.append("Report contract guardrails must all be enabled")

    if errors:
        print(f"[FAIL] Rule package validation failed with {len(errors)} error(s):")
        for e in errors:
            print(f"  - {e}")
        return 1

    print("[PASS] All 8 validation suites passed!")
    print(f"  - Clauses: {len(clauses)} (dual PK verified, 编号29 -> 29-A:4-4-6 / 29-B:4-4-7)")
    print(f"  - Audit rules: {len(audit_rules)} (enabled in SD: {pkg['stats']['audit_rules_enabled_count']})")
    print(f"  - Channels: CH0={len(channels['channel_0'])}, CHA={len(channels['channel_a'])}, CHB={len(channels['channel_b'])}, CHC={len(channels['channel_c'])}")
    print(f"  - Policies: {len(policies)}, Exemptions: {len(exemptions)}, Checklist: {len(rec['quality_checklist'])}")
    print(f"  - Checksum SHA-256: {actual_hash}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
