#!/usr/bin/env python3
"""
将编译后的 L1+L2 规则包 JSON 生成幂等 PostgreSQL INSERT/UPSERT SQL 脚本。
用法：
  python3 migrations/0002_generate_seed_sql.py --output /tmp/seed_sd_rules.sql
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def sql_str(val: str | None) -> str:
    if val is None:
        return "NULL"
    return "'" + val.replace("'", "''") + "'"


def sql_jsonb(obj: object) -> str:
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return sql_str(raw) + "::jsonb"


def sql_bool(val: bool) -> str:
    return "TRUE" if val else "FALSE"


def main() -> None:
    ws_dir = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Generate idempotent PostgreSQL seed SQL from compiled rule package.")
    parser.add_argument(
        "--package",
        default=str(ws_dir / "rules/provinces/sd/v3.0.0-sd/compiled_effective_package.json"),
        help="Path to compiled_effective_package.json",
    )
    parser.add_argument("--output", required=True, help="Output .sql file path")
    args = parser.parse_args()

    pkg = json.loads(Path(args.package).read_text(encoding="utf-8"))
    pkg_id = pkg["package_id"]
    lines = [
        f"-- Auto-generated idempotent seed SQL for {pkg_id} (SHA-256: {pkg['checksum_sha256']})",
        "BEGIN;",
        "",
        "INSERT INTO rule_baseline_package (package_id, province_code, version, status, checksum_sha256, eval_gate_passed, hotwords_json, policy_switches, created_by)",
        f"VALUES ({sql_str(pkg_id)}, {sql_str(pkg['province_code'])}, {sql_str(pkg['version'])}, {sql_str(pkg['status'])}, {sql_str(pkg['checksum_sha256'])}, TRUE, {sql_jsonb(pkg.get('hotwords', []))}, {sql_jsonb(pkg.get('policy_switches', {}))}, 'rule-compiler')",
        "ON CONFLICT (package_id) DO UPDATE SET checksum_sha256 = EXCLUDED.checksum_sha256, policy_switches = EXCLUDED.policy_switches, hotwords_json = EXCLUDED.hotwords_json;",
        "",
    ]

    for c in pkg["clauses"]:
        lines.append(
            "INSERT INTO rule_clause_def (package_id, clause_no_n, clause_sub_key, clause_code, l1_category, l2_category, clause_text, severity_tier, ext_miit_freq, total_db_freq, is_burden_reversed, is_compound_clause, policy_40_enabled, time_threshold_dsl, mounted_rules_json, enabled) "
            f"VALUES ({sql_str(pkg_id)}, {c['clause_no_n']}, {sql_str(c['clause_sub_key'])}, {sql_str(c['clause_code'])}, {sql_str(c['l1_category'])}, {sql_str(c['l2_category'])}, {sql_str(c['clause_text'])}, {sql_str(c['severity_tier'])}, {c['ext_miit_freq']}, {c['total_db_freq']}, {sql_bool(c['is_burden_reversed'])}, {sql_bool(c['is_compound_clause'])}, {sql_bool(c.get('policy_40_applicable', False))}, {sql_jsonb(c['time_threshold'])}, {sql_jsonb(c['mounted_rules'])}, {sql_bool(c['enabled'])}) "
            "ON CONFLICT (package_id, clause_code) DO UPDATE SET clause_text = EXCLUDED.clause_text, severity_tier = EXCLUDED.severity_tier, is_burden_reversed = EXCLUDED.is_burden_reversed;"
        )

    lines.append("")
    for a in pkg["audit_rules"]:
        lines.append(
            "INSERT INTO rule_audit_item_def (package_id, rule_id, dimension, layer_scope, target_att_codes, rule_name, check_prompt, check_detail, execution_engine, severity_raw, severity_effective, source_raw, mapped_clause_codes, enabled) "
            f"VALUES ({sql_str(pkg_id)}, {sql_str(a['rule_id'])}, {sql_str(a['dimension'])}, {sql_str(a['layer_scope'])}, {sql_jsonb(a.get('target_att_codes', []))}, {sql_str(a['rule_name'])}, {sql_str(a['check_prompt'])}, {sql_str(a.get('check_detail'))}, {sql_str(a['execution_engine'])}, {sql_str(a['severity_raw'])}, {sql_str(a['severity_effective'])}, {sql_str(a['source_raw'])}, {sql_jsonb(a['mapped_clause_codes'])}, {sql_bool(a['enabled'])}) "
            "ON CONFLICT (package_id, rule_id) DO UPDATE SET severity_effective = EXCLUDED.severity_effective, mapped_clause_codes = EXCLUDED.mapped_clause_codes, enabled = EXCLUDED.enabled;"
        )

    lines.append("")
    for p in pkg["policies"]:
        lines.append(
            "INSERT INTO rule_policy_exemption_def (package_id, entry_type, entry_code, title, content_dsl, confidence_level, affected_clauses, enabled) "
            f"VALUES ({sql_str(pkg_id)}, 'POLICY', {sql_str(p['policy_id'])}, {sql_str(p['title'])}, {sql_jsonb(p)}, {sql_str(p['confidence_level'])}, {sql_jsonb(p['affected_clauses'])}, TRUE) "
            "ON CONFLICT (package_id, entry_type, entry_code) DO UPDATE SET content_dsl = EXCLUDED.content_dsl;"
        )

    for ex in pkg["exemptions"]:
        lines.append(
            "INSERT INTO rule_policy_exemption_def (package_id, entry_type, entry_code, title, content_dsl, affected_clauses, strict_boundary, enabled) "
            f"VALUES ({sql_str(pkg_id)}, 'EXEMPTION', {sql_str(ex['exemption_id'])}, {sql_str(ex['scene'])}, {sql_jsonb(ex)}, {sql_jsonb([ex['clause_code']])}, {sql_str(ex['strict_boundary'])}, TRUE) "
            "ON CONFLICT (package_id, entry_type, entry_code) DO UPDATE SET content_dsl = EXCLUDED.content_dsl, strict_boundary = EXCLUDED.strict_boundary;"
        )

    lines.extend(["", "COMMIT;", ""])
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"[OK] Generated {len(lines)} lines of seed SQL -> {out}")


if __name__ == "__main__":
    main()
